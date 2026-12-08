import hashlib
import json
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.repository import ResearchExperimentRepository
from app.modules.backtest_experiments.research.schemas import (
    FEATURES_VERSION,
    RESEARCH_EXPERIMENT_VERSION,
    RESEARCH_QUEUE,
    STATISTICS_VERSION,
    ResearchExperimentCreate,
    ResearchExperimentRead,
)
from app.modules.backtest_experiments.research.session_rules import timezone_fingerprints
from app.modules.data_sources.models import DataSource
from app.modules.job_queue.models import JobQueueJobType, JobQueuePriority
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.market_research.configuration import ENGINE_VERSION
from app.modules.symbols.models import Symbol

TERMINAL_RESEARCH_STATUSES = {"completed", "completed_with_warnings", "cancelled"}


def content_identity(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


class HistoricalResearchService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session, self.settings = session, settings
        self.repository = ResearchExperimentRepository(session)

    def require_enabled(self) -> None:
        if (
            not self.settings.historical_research_enabled
            or not self.settings.market_research_enabled
        ):
            raise AppError(
                409,
                "historical_research_disabled",
                "Historical experiments require both historical and market research to be enabled",
            )

    async def submit(self, request: ResearchExperimentCreate) -> BacktestExperimentRun:
        self.require_enabled()
        if request.data_cutoff_at > utc_now():
            raise AppError(422, "future_dataset_cutoff", "Dataset cutoff cannot be in the future")
        if request.end_at - request.start_at > timedelta(
            days=self.settings.historical_research_max_days
        ):
            raise AppError(422, "research_range_limit", "Dataset exceeds configured date range")
        if (
            len(request.series) > self.settings.historical_research_max_symbols
            or request.total_observations > self.settings.historical_research_max_observations
        ):
            raise AppError(
                422,
                "research_dataset_limit",
                "Dataset exceeds configured symbol or observation limit",
            )
        metadata = await self.resolve_series(request)
        timezone_rules = timezone_fingerprints(tuple(item.timezone for item in request.sessions))
        payload = request.model_dump(mode="json", by_alias=True)
        identity_payload = {key: value for key, value in payload.items() if key != "name"}
        manifest: dict[str, object] = {
            "request": payload,
            "series": metadata,
            "engineVersion": ENGINE_VERSION,
            "statisticsVersion": STATISTICS_VERSION,
            "featureVersion": FEATURES_VERSION,
            "qualityPolicy": "both_frames_ready_v1",
            "experimentVersion": RESEARCH_EXPERIMENT_VERSION,
            "outcomeVersion": request.outcome_definition.identity,
            "timezoneRuleFingerprints": timezone_rules,
            "execution": {
                "batchSize": self.settings.historical_research_batch_size,
                "maxCohorts": self.settings.historical_research_max_cohorts,
            },
        }
        dataset_fields = (
            "series",
            "startAt",
            "endAt",
            "dataCutoffAt",
            "cadenceCandles",
            "researchConfiguration",
            "outcomeDefinition",
            "horizonsMinutes",
            "revision",
            "sessions",
            "sessionsVersion",
            "deviationPeriod",
            "deviationBoundaries",
        )
        manifest["datasetIdentity"] = content_identity(
            {key: identity_payload[key] for key in dataset_fields}
            | {
                "resolvedSeries": metadata,
                "timezoneRuleFingerprints": timezone_rules,
                "engineVersion": ENGINE_VERSION,
            }
        )
        identity = content_identity(
            identity_payload
            | {
                "resolvedSeries": metadata,
                "timezoneRuleFingerprints": timezone_rules,
                "engineVersion": ENGINE_VERSION,
                "statisticsVersion": STATISTICS_VERSION,
                "featureVersion": FEATURES_VERSION,
            }
        )
        await self.session.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"historical-research-submit:{request.workspace_id}"},
        )
        existing = await self.repository.by_identity(request.workspace_id, identity)
        if existing is not None:
            return existing
        active = await self.session.scalar(
            select(func.count())
            .select_from(BacktestExperimentRun)
            .where(
                BacktestExperimentRun.workspace_id == request.workspace_id,
                BacktestExperimentRun.research_identity.is_not(None),
                BacktestExperimentRun.status.in_(["queued", "running"]),
            )
        )
        if int(active or 0) >= self.settings.historical_research_max_active_experiments:
            raise AppError(
                409, "research_capacity", "Workspace has reached its active experiment limit"
            )
        run = BacktestExperimentRun(
            workspace_id=request.workspace_id,
            name=request.name,
            status="queued",
            experiment_version=RESEARCH_EXPERIMENT_VERSION,
            research_identity=identity,
            filters_json=manifest,
            cohort_dimensions_json=list(request.cohort_dimensions),
            horizons_json=list(request.horizons_minutes),
            minimum_sample_size=request.sample_requirements.minimum,
            summary="Historical research queued; results are not yet available.",
            research_state_json={
                "phase": "replay",
                "cursor": 0,
                "generation": 0,
                "expectedObservations": request.total_observations,
                "processedObservations": 0,
                "qualityExcluded": 0,
                "missingOutcomes": 0,
                "partitionExcludedOutcomes": 0,
                "eligibleOutcomes": 0,
                "datasetFingerprint": content_identity(manifest["datasetIdentity"]),
                "startedAt": None,
                "completedAt": None,
            },
        )
        self.session.add(run)
        await self.session.flush()
        await self.enqueue_checkpoint(run)
        return run

    async def resolve_series(self, request: ResearchExperimentCreate) -> list[dict[str, object]]:
        sources = {
            source.id: source
            for source in (
                await self.session.scalars(
                    select(DataSource).where(
                        DataSource.id.in_([item.source_id for item in request.series]),
                        DataSource.workspace_id == request.workspace_id,
                    )
                )
            ).all()
        }
        symbols = {
            symbol.id: symbol
            for symbol in (
                await self.session.scalars(
                    select(Symbol).where(Symbol.id.in_([item.symbol_id for item in request.series]))
                )
            ).all()
        }
        metadata: list[dict[str, object]] = []
        for item in request.series:
            source, symbol = sources.get(item.source_id), symbols.get(item.symbol_id)
            if source is None or symbol is None:
                raise AppError(
                    404,
                    "research_series_not_found",
                    "Symbol or data source is unavailable in this workspace",
                )
            metadata.append(
                {
                    "symbolId": str(symbol.id),
                    "sourceId": str(source.id),
                    "symbol": symbol.symbol,
                    "exchange": source.provider,
                    "marketType": symbol.market_type,
                    "sourceType": source.source_type,
                }
            )
        return metadata

    async def enqueue_checkpoint(self, run: BacktestExperimentRun) -> None:
        state = dict(run.research_state_json or {})
        identity = (
            f"research:{run.id}:{state.get('generation', 0)}:{state['phase']}:{state['cursor']}"
        )
        job = await JobQueueService(self.session, self.settings).enqueue_job(
            JobQueueJobCreate(
                workspace_id=run.workspace_id,
                queue_name=RESEARCH_QUEUE,
                job_type=JobQueueJobType.HISTORICAL_RESEARCH,
                priority=JobQueuePriority.LOW,
                idempotency_key=identity,
                payload_json={
                    "experimentId": str(run.id),
                    "cursor": state["cursor"],
                    "phase": state["phase"],
                    "generation": state.get("generation", 0),
                },
            ),
            commit=False,
        )
        run.research_state_json = {**state, "jobId": str(job.id)}
        await self.session.flush()

    async def get(
        self, workspace_id: UUID, run_id: UUID, lock: bool = False
    ) -> BacktestExperimentRun:
        run = await self.repository.get(workspace_id, run_id, lock)
        if run is None:
            raise AppError(
                404, "research_experiment_not_found", "Historical research experiment not found"
            )
        return run

    async def cancel(self, workspace_id: UUID, run_id: UUID) -> BacktestExperimentRun:
        run = await self.get(workspace_id, run_id, lock=True)
        if run.status in TERMINAL_RESEARCH_STATUSES or run.status == "failed":
            return run
        run.status = "cancelled"
        run.summary = "Research cancelled at a durable batch boundary; partial records are not completed statistics."
        run.research_state_json = {
            **(run.research_state_json or {}),
            "completedAt": utc_now().isoformat(),
        }
        await self.session.flush()
        return run

    async def retry(self, workspace_id: UUID, run_id: UUID, reason: str) -> BacktestExperimentRun:
        self.require_enabled()
        await self.session.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"historical-research-submit:{workspace_id}"},
        )
        run = await self.get(workspace_id, run_id, lock=True)
        if run.status != "failed":
            raise AppError(409, "research_not_failed", "Only failed experiments may be retried")
        active = await self.session.scalar(
            select(func.count())
            .select_from(BacktestExperimentRun)
            .where(
                BacktestExperimentRun.workspace_id == workspace_id,
                BacktestExperimentRun.research_identity.is_not(None),
                BacktestExperimentRun.status.in_(["queued", "running"]),
            )
        )
        if int(active or 0) >= self.settings.historical_research_max_active_experiments:
            raise AppError(
                409, "research_capacity", "Workspace has reached its active experiment limit"
            )
        state = dict(run.research_state_json or {})
        run.status, run.error_message = "queued", None
        run.research_state_json = {
            **state,
            "generation": int(str(state.get("generation", 0))) + 1,
            "retryReason": reason,
            "completedAt": None,
        }
        await self.enqueue_checkpoint(run)
        return run

    @staticmethod
    def read(run: BacktestExperimentRun) -> ResearchExperimentRead:
        state = dict(run.research_state_json or {})
        result = state.pop("results", None)
        return ResearchExperimentRead(
            id=run.id,
            workspace_id=run.workspace_id,
            name=run.name,
            status=run.status,
            experiment_version=run.experiment_version,
            dataset_identity=str(run.filters_json["datasetIdentity"]),
            manifest=run.filters_json,
            progress=state,
            results=result
            if isinstance(result, dict) and run.status in {"completed", "completed_with_warnings"}
            else None,
            error_message=run.error_message,
            created_at=run.created_at,
        )
