from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.service import fingerprint
from app.modules.data_sources.models import DataSource
from app.modules.candles.timeframes import timeframe_duration
from app.modules.job_queue.models import JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.paper_lab.models import (
    HypotheticalDecision,
    PaperCommand,
    PaperSimulationRun,
    VirtualPortfolio,
)
from app.modules.paper_lab.schemas import (
    Account,
    Command,
    PortfolioCreate,
    RunConfiguration,
    RunCreate,
    TERMINAL,
    QUEUE,
)
from app.modules.research_copilot.privacy import safe_user_text
from app.modules.research_copilot.service import CopilotService
from app.modules.symbols.models import Symbol


class PaperLabService:
    def __init__(
        self, session: AsyncSession, settings: Settings, workspace_id: UUID, user_id: UUID
    ) -> None:
        self.session, self.settings, self.workspace_id, self.user_id = (
            session,
            settings,
            workspace_id,
            user_id,
        )

    async def authorize(self) -> None:
        await CopilotService(
            self.session, self.settings, self.workspace_id, self.user_id
        ).active_user()

    def enabled(self) -> None:
        if not self.settings.paper_lab_enabled:
            raise AppError(503, "paper_lab_disabled", "Historical Paper Lab is disabled.")

    async def lock(self) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {"scope": f"paper_lab:{self.workspace_id}"},
        )
        await self.authorize()

    async def portfolio(self, identifier: UUID) -> VirtualPortfolio:
        await self.authorize()
        row = await self.session.scalar(
            select(VirtualPortfolio).where(
                VirtualPortfolio.id == identifier,
                VirtualPortfolio.workspace_id == self.workspace_id,
                VirtualPortfolio.user_id == self.user_id,
            )
        )
        if row is None:
            raise AppError(
                404,
                "paper_portfolio_missing",
                "Virtual portfolio is unavailable for this owner and workspace.",
            )
        return row

    async def run(self, identifier: UUID, *, lock: bool = False) -> PaperSimulationRun:
        await self.authorize()
        query = (
            select(PaperSimulationRun)
            .join(VirtualPortfolio, VirtualPortfolio.id == PaperSimulationRun.portfolio_id)
            .where(
                PaperSimulationRun.id == identifier,
                PaperSimulationRun.workspace_id == self.workspace_id,
                VirtualPortfolio.workspace_id == self.workspace_id,
                VirtualPortfolio.user_id == self.user_id,
            )
        )
        if lock:
            query = query.with_for_update(of=PaperSimulationRun).execution_options(
                populate_existing=True
            )
        row = await self.session.scalar(query)
        if row is None:
            raise AppError(
                404,
                "paper_run_missing",
                "Historical simulation is unavailable for this owner and workspace.",
            )
        return row

    async def create_portfolio(self, payload: PortfolioCreate) -> VirtualPortfolio:
        await self.lock()
        identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
        old = await self.session.scalar(
            select(VirtualPortfolio).where(
                VirtualPortfolio.workspace_id == self.workspace_id,
                VirtualPortfolio.user_id == self.user_id,
                VirtualPortfolio.request_id == payload.request_id,
            )
        )
        if old:
            if old.identity_key != identity:
                raise AppError(
                    409,
                    "paper_request_conflict",
                    "Request identity was used for another virtual portfolio.",
                )
            return old
        self.enabled()
        count = await self.session.scalar(
            select(func.count())
            .select_from(VirtualPortfolio)
            .where(
                VirtualPortfolio.workspace_id == self.workspace_id,
                VirtualPortfolio.user_id == self.user_id,
            )
        )
        if count >= self.settings.paper_lab_max_portfolios:
            raise AppError(429, "paper_portfolio_limit", "Virtual portfolio allowance was reached.")
        row = VirtualPortfolio(
            id=uuid4(),
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            request_id=payload.request_id,
            identity_key=identity,
            name=safe_user_text(payload.name, 120),
            starting_balance=payload.starting_balance,
            currency=payload.currency,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def enqueue(self, run: PaperSimulationRun, purpose: str) -> UUID:
        job = await JobQueueService(self.session, self.settings).enqueue_job(
            JobQueueJobCreate(
                workspace_id=self.workspace_id,
                queue_name=QUEUE,
                job_type=JobQueueJobType.PAPER_REPLAY,
                idempotency_key=f"paper:{run.id}:{purpose}:{uuid4()}",
                payload_json={"runId": str(run.id), "purpose": purpose},
                max_attempts=3,
            ),
            commit=False,
        )
        run.job_id, run.deadline_at = (
            job.id,
            utc_now() + timedelta(seconds=self.settings.paper_lab_job_deadline_seconds),
        )
        return job.id

    async def create_run(self, portfolio_id: UUID, payload: RunCreate) -> PaperSimulationRun:
        await self.lock()
        portfolio = await self.portfolio(portfolio_id)
        identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
        old = await self.session.scalar(
            select(PaperSimulationRun).where(
                PaperSimulationRun.portfolio_id == portfolio.id,
                PaperSimulationRun.request_id == payload.request_id,
            )
        )
        if old:
            if old.identity_key != identity:
                raise AppError(
                    409,
                    "paper_request_conflict",
                    "Request identity was used for another simulation.",
                )
            return old
        self.enabled()
        versions = await self.session.scalar(
            select(func.count())
            .select_from(PaperSimulationRun)
            .where(PaperSimulationRun.portfolio_id == portfolio.id)
        )
        if versions >= self.settings.paper_lab_max_runs_per_portfolio:
            raise AppError(
                429, "paper_version_limit", "Historical simulation version allowance was reached."
            )
        if portfolio.archived_at:
            raise AppError(
                409, "paper_archived", "Archived virtual portfolios cannot start new versions."
            )
        if payload.previous_run_id:
            previous = await self.run(payload.previous_run_id)
            if previous.portfolio_id != portfolio.id or previous.status not in TERMINAL | {
                "incomplete",
                "paused",
            }:
                raise AppError(
                    409,
                    "paper_reset_state",
                    "Reset must reference an inactive version of this portfolio.",
                )
        config = RunConfiguration(
            timeframe=payload.timeframe,
            start_at=payload.start_at,
            end_at=payload.end_at,
            series=payload.series,
            costs=payload.costs,
            starting_balance=portfolio.starting_balance,
            currency=portfolio.currency,
        )
        if (
            config.steps > self.settings.paper_lab_max_observations
            or config.end_at - config.start_at > timedelta(days=self.settings.paper_lab_max_days)
            or len(config.series) > self.settings.paper_lab_max_symbols
        ):
            raise AppError(
                422,
                "paper_dataset_limit",
                "Historical simulation exceeds configured date, symbol or observation bounds.",
            )
        active = await self.session.scalar(
            select(func.count())
            .select_from(PaperSimulationRun)
            .where(
                PaperSimulationRun.workspace_id == self.workspace_id,
                PaperSimulationRun.status.in_(["preparing", "running"]),
            )
        )
        if active >= self.settings.paper_lab_workspace_concurrency:
            raise AppError(
                429, "paper_workspace_limit", "Concurrent simulation allowance was reached."
            )
        metadata = []
        for series in config.series:
            symbol = await self.session.get(Symbol, series.symbol_id)
            source = await self.session.scalar(
                select(DataSource).where(
                    DataSource.id == series.source_id, DataSource.workspace_id == self.workspace_id
                )
            )
            source_config = source.config_json if source else {}
            market = source_config.get(
                "market_type",
                source_config.get(
                    "marketType", "spot" if source and source.provider == "binance" else None
                ),
            )
            if (
                symbol is None
                or source is None
                or symbol.market_type != "crypto"
                or symbol.quote_asset != portfolio.currency
                or market != "spot"
            ):
                raise AppError(
                    422,
                    "paper_spot_source",
                    "Use explicitly identified historical Spot crypto data with USDT quote units and one workspace source per symbol.",
                )
            base = symbol.base_asset or symbol.symbol.removesuffix(portfolio.currency)
            prefixes = [
                base[: -len(suffix)]
                for suffix in MonitoringSettings().leveraged_suffixes
                if base.endswith(suffix)
            ]
            underlying = (
                await self.session.scalar(
                    select(Symbol.id)
                    .where(Symbol.market_type == "crypto", Symbol.base_asset.in_(prefixes))
                    .limit(1)
                )
                if prefixes
                else None
            )
            if underlying is not None or source_config.get("product_type") in {
                "leveraged",
                "futures",
                "margin",
            }:
                raise AppError(
                    422,
                    "paper_leveraged_product",
                    "Leveraged products and derivatives are outside historical Spot simulation.",
                )
            metadata.append(
                {
                    "symbolId": str(symbol.id),
                    "sourceId": str(source.id),
                    "symbol": symbol.symbol,
                    "baseAsset": symbol.base_asset,
                    "quoteAsset": symbol.quote_asset,
                    "exchange": source.provider,
                    "marketType": market,
                }
            )
        account = Account(cash=config.starting_balance)
        row = PaperSimulationRun(
            id=uuid4(),
            workspace_id=self.workspace_id,
            portfolio_id=portfolio.id,
            previous_run_id=payload.previous_run_id,
            request_id=payload.request_id,
            identity_key=identity,
            configuration_json=config.model_dump(mode="json"),
            series_json=metadata,
            status="preparing",
            replay_at=config.start_at,
            prepared_count=0,
            next_decision=0,
            dataset_hash=fingerprint(
                {"config": config.model_dump(mode="json"), "series": metadata}
            ),
            cash=account.cash,
            account_json=account.model_dump(mode="json"),
        )
        self.session.add(row)
        await self.session.flush()
        await self.enqueue(row, "prepare")
        return row

    async def command(self, identifier: UUID, payload: Command) -> PaperCommand:
        await self.lock()
        run = await self.run(identifier, lock=True)
        identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
        previous = await self.session.scalar(
            select(PaperCommand).where(
                PaperCommand.run_id == run.id, PaperCommand.request_id == payload.request_id
            )
        )
        if previous:
            if previous.identity_key != identity:
                raise AppError(
                    409, "paper_request_conflict", "Replay request identity was already used."
                )
            return previous
        if run.status in TERMINAL or (
            payload.action not in {"pause", "cancel"} and payload.expected_clock != run.replay_at
        ):
            raise AppError(
                409,
                "paper_clock_changed",
                "Replay clock or lifecycle changed. Reload the stored simulation.",
            )
        config = RunConfiguration.model_validate(run.configuration_json)
        if payload.action in {"cancel", "pause"}:
            run.status = "cancelled" if payload.action == "cancel" else "paused"
            if payload.action == "cancel":
                pending = (
                    await self.session.scalars(
                        select(HypotheticalDecision).where(
                            HypotheticalDecision.run_id == run.id,
                            HypotheticalDecision.status == "pending",
                        )
                    )
                ).all()
                for decision in pending:
                    decision.status = "cancelled"
            run.job_id, run.target_at = None, None
        else:
            self.enabled()
            if (await self.portfolio(run.portfolio_id)).archived_at is not None:
                raise AppError(409, "paper_archived", "Archived portfolios cannot resume replay.")
            active = await self.session.scalar(
                select(func.count())
                .select_from(PaperSimulationRun)
                .where(
                    PaperSimulationRun.workspace_id == self.workspace_id,
                    PaperSimulationRun.status.in_(["preparing", "running"]),
                )
            )
            if active >= self.settings.paper_lab_workspace_concurrency:
                raise AppError(
                    429, "paper_workspace_limit", "Concurrent simulation allowance was reached."
                )
            if run.status in {"running", "preparing"}:
                raise AppError(409, "paper_busy", "A bounded replay job is already active.")
            if payload.action == "prepare":
                run.status = "preparing"
                await self.enqueue(run, "prepare")
            else:
                if run.prepared_count != config.steps + 1:
                    raise AppError(
                        409,
                        "paper_not_synchronized",
                        "Prepare the complete historical dataset before replay.",
                    )
                run.target_at = min(
                    config.end_at,
                    run.replay_at
                    + timeframe_duration(config.timeframe)
                    * min(payload.steps, self.settings.paper_lab_max_observations),
                )
                run.status = "running"
                await self.enqueue(run, "advance")
        row = PaperCommand(
            id=uuid4(),
            workspace_id=self.workspace_id,
            run_id=run.id,
            request_id=payload.request_id,
            identity_key=identity,
            action=payload.action,
            result_json={
                "runId": str(run.id),
                "status": run.status,
                "clock": run.replay_at.isoformat(),
                "targetAt": run.target_at.isoformat() if run.target_at else None,
                "jobId": str(run.job_id) if run.job_id else None,
            },
        )
        self.session.add(row)
        await self.session.flush()
        return row
