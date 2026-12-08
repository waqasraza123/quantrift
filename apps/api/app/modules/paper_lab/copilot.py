from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.ai_research.schemas import EvidenceArtifactType, EvidenceRecord
from app.modules.paper_lab.accounting import WARNINGS
from app.modules.paper_lab.models import (
    HistoricalValuation,
    HypotheticalDecision,
    PaperDecisionReview,
    SimulatedTransaction,
)
from app.modules.paper_lab.reading import (
    compare_runs,
    decision_read,
    portfolio_read,
    review_read,
    run_read,
    transaction_read,
)
from app.modules.paper_lab.schemas import RunConfiguration
from app.modules.paper_lab.service import PaperLabService
from app.modules.research_copilot.schemas import ResolvedContext, ToolName, ToolRequest, ToolResult


class SimulationResearchReader:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        context: ResolvedContext,
        user_id: UUID | None,
    ) -> None:
        self.session, self.settings, self.context, self.user_id = (
            session,
            settings,
            context,
            user_id,
        )

    async def invoke(self, request: ToolRequest) -> ToolResult:
        if self.user_id is None:
            raise AppError(
                403,
                "paper_private_tools",
                "Virtual accounting tools require an authenticated owning user and are unavailable to external integrations.",
            )
        if self.context.selection.mode != "retrospective":
            return ToolResult(
                name=request.name,
                status="TEMPORALLY_UNAVAILABLE",
                limitations=(
                    "Simulation results and reviews require an explicitly selected retrospective context. No future accounting was retrieved.",
                ),
            )
        identifier = request.arguments.simulation_id or self.context.selection.simulation_id
        if identifier is None or identifier != self.context.selection.simulation_id:
            return ToolResult(
                name=request.name,
                status="CLARIFICATION_REQUIRED",
                limitations=(
                    "Explicitly select the owned completed simulation in the conversation context before requesting historical reflection.",
                ),
            )
        service = PaperLabService(
            self.session, self.settings, self.context.workspace_id, self.user_id
        )
        run = await service.run(identifier)
        if (
            run.status != "completed"
            or run.completed_at is None
            or max(run.completed_at, run.replay_at) > self.context.evidence_cutoff
        ):
            return ToolResult(
                name=request.name,
                status="TEMPORALLY_UNAVAILABLE",
                limitations=(
                    "The simulation was not completed and eligible by the selected retrospective cutoff.",
                ),
            )
        config = RunConfiguration.model_validate(run.configuration_json)
        primary = config.series[0]
        if self.context.symbol_id is not None and not any(
            item.symbol_id == self.context.symbol_id and item.source_id == self.context.source_id
            for item in config.series
        ):
            return ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=(
                    "The selected snapshot and virtual simulation have different symbol/source populations.",
                ),
            )
        records: list[EvidenceRecord] = []

        def add(
            kind: EvidenceArtifactType,
            artifact_id: UUID,
            payload: dict[str, object],
            at: datetime = run.completed_at,
        ) -> None:
            records.append(
                EvidenceRecord(
                    id=f"{kind}:{artifact_id}:{request.name.value}",
                    artifact_type=kind,
                    artifact_id=artifact_id,
                    path=kind,
                    workspace_id=service.workspace_id,
                    symbol_id=primary.symbol_id,
                    source_id=primary.source_id,
                    available_at=at,
                    phase="subsequent",
                    label="Stored virtual historical simulation evidence; no real funds or orders",
                    payload={"simulationId": str(run.id), **payload},
                )
            )

        if request.name == ToolName.SIMULATION:
            summary = (await run_read(service, run)).model_dump(mode="json")
            if isinstance(summary.get("performance"), dict):
                summary["performance"].pop("curve", None)
            add(
                "simulation",
                run.id,
                {
                    "summary": summary,
                    "accountingAuthority": "deterministic_backend",
                    "limitations": list(WARNINGS),
                },
            )
        elif request.name == ToolName.PORTFOLIO:
            add(
                "virtual_portfolio",
                run.portfolio_id,
                {
                    "portfolio": portfolio_read(
                        await service.portfolio(run.portfolio_id)
                    ).model_dump(mode="json"),
                    "account": run.account_json,
                },
            )
        elif request.name == ToolName.COSTS:
            add(
                "simulation",
                run.id,
                {
                    "costAssumptions": config.costs.model_dump(mode="json"),
                    "totalCosts": run.performance_json.get("totalCosts"),
                    "feesAndFixedCosts": run.performance_json.get("feesAndFixedCosts"),
                    "priceAdjustmentCosts": run.performance_json.get("priceAdjustmentCosts"),
                    "definition": "Adverse price adjustment is included in recorded gross price; it is not charged twice in the ledger.",
                },
            )
        elif request.name == ToolName.EQUITY:
            rows = (
                await self.session.scalars(
                    select(HistoricalValuation)
                    .where(
                        HistoricalValuation.run_id == run.id,
                        HistoricalValuation.workspace_id == service.workspace_id,
                        HistoricalValuation.at <= self.context.evidence_cutoff,
                    )
                    .order_by(HistoricalValuation.at, HistoricalValuation.complete)
                    .offset(request.arguments.offset)
                    .limit(request.arguments.limit)
                )
            ).all()
            for row in rows:
                add("equity_curve", row.id, {"valuation": row.result_json})
        elif request.name == ToolName.SIMULATION_COMPARISON:
            baseline = (
                await service.run(request.arguments.other_simulation_id)
                if request.arguments.other_simulation_id
                else None
            )
            if baseline and (
                baseline.completed_at is None
                or baseline.completed_at > self.context.evidence_cutoff
            ):
                return ToolResult(
                    name=request.name,
                    status="TEMPORALLY_UNAVAILABLE",
                    limitations=("The selected comparison was unavailable at this cutoff.",),
                )
            add(
                "simulation",
                run.id,
                {"comparison": await compare_runs(service, run, baseline.id if baseline else None)},
            )
        else:
            model = {
                ToolName.DECISION: HypotheticalDecision,
                ToolName.TRANSACTION: SimulatedTransaction,
                ToolName.REVIEW: PaperDecisionReview,
            }[request.name]
            query = select(model).where(
                model.run_id == run.id, model.workspace_id == service.workspace_id
            )
            if request.name == ToolName.DECISION and request.arguments.decision_id:
                query = query.where(model.id == request.arguments.decision_id)
            if request.name == ToolName.REVIEW:
                query = query.where(
                    PaperDecisionReview.available_at <= self.context.evidence_cutoff
                )
                if request.arguments.decision_id:
                    query = query.where(
                        PaperDecisionReview.decision_id == request.arguments.decision_id
                    )
            if request.name == ToolName.TRANSACTION and request.arguments.transaction_id:
                query = query.where(model.id == request.arguments.transaction_id)
            rows = (
                await self.session.scalars(
                    query.order_by(model.created_at, model.id)
                    .offset(request.arguments.offset)
                    .limit(request.arguments.limit)
                )
            ).all()
            for row in rows:
                if request.name == ToolName.DECISION:
                    add(
                        "hypothetical_decision",
                        row.id,
                        {
                            "decision": decision_read(row).model_dump(mode="json"),
                            "noteAuthority": "user_authored_not_market_fact",
                        },
                    )
                elif request.name == ToolName.TRANSACTION:
                    add(
                        "simulated_transaction",
                        row.id,
                        {"transaction": transaction_read(row).model_dump(mode="json")},
                    )
                else:
                    add(
                        "simulation_review",
                        row.id,
                        {
                            "review": review_read(row).model_dump(mode="json"),
                            "reviewAuthority": "user_assertions_not_verified_market_facts",
                        },
                        row.available_at,
                    )
        return ToolResult(
            name=request.name,
            status="AVAILABLE" if records else "NOT_FOUND",
            evidence=tuple(records),
            limitations=WARNINGS
            + (
                "Original reasoning, accounting outcomes and user retrospective assertions remain separate. Do not infer correctness from virtual profitability.",
            ),
        )
