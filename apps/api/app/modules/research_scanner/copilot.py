from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.ai_research.schemas import EvidenceRecord
from app.modules.research_copilot.schemas import ResolvedContext, ToolName, ToolRequest, ToolResult
from app.modules.research_scanner.models import HistoricalDiscoveryObservation, ResearchDiscoveryRun


class ScannerEvidenceReader:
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
        context = self.context
        if (
            not self.settings.scheduled_research_enabled
            or self.user_id is None
            or context.symbol_id is None
            or context.source_id is None
        ):
            return ToolResult(
                name=request.name,
                status="NOT_FOUND",
                limitations=(
                    "Select an owned historical snapshot to retrieve scanner evidence in the same symbol, dataset and cutoff context.",
                ),
            )
        reference = request.arguments.evidence_id or ""
        referenced_id = None
        if reference.startswith("scanner:"):
            parts = reference.split(":")
            try:
                if len(parts) != 3 or parts[1] not in {"digest", "observation"}:
                    raise ValueError("Unknown scanner evidence kind")
                referenced_id = UUID(parts[2])
            except (IndexError, ValueError):
                return ToolResult(
                    name=request.name,
                    status="NOT_FOUND",
                    limitations=("Choose an exact stored scanner evidence reference.",),
                )
        if request.name == ToolName.SCANNER_DIGESTS or reference.startswith("scanner:digest:"):
            records = await self.digests(request, referenced_id)
        else:
            records = await self.observations(request, referenced_id)
        bounded: list[EvidenceRecord] = []
        size = 0
        for record in records:
            size += len(record.model_dump_json().encode())
            if size > self.settings.research_copilot_max_context_bytes - 2048:
                break
            bounded.append(record)
        return ToolResult(
            name=request.name,
            status="AVAILABLE" if bounded else "BUDGET_EXCEEDED" if records else "NOT_FOUND",
            evidence=tuple(bounded),
            limitations=(
                "Only stored descriptive evidence within the selected dataset and historical cutoff is retrieved. Digest counts describe the persisted research universe, not predicted outcomes. Notes are user interpretation and are excluded.",
            ),
        )

    async def digests(
        self, request: ToolRequest, referenced_id: UUID | None
    ) -> list[EvidenceRecord]:
        context = self.context
        if context.symbol_id is None or context.source_id is None:
            return []
        query = select(ResearchDiscoveryRun).where(
            ResearchDiscoveryRun.workspace_id == context.workspace_id,
            ResearchDiscoveryRun.user_id == self.user_id,
            ResearchDiscoveryRun.status.in_(["completed", "partial"]),
            ResearchDiscoveryRun.observation_at <= context.evidence_cutoff,
            ResearchDiscoveryRun.targets_json.contains(
                [{"symbol_id": str(context.symbol_id), "source_id": str(context.source_id)}]
            ),
        )
        selected = referenced_id or request.arguments.discovery_run_id
        if selected:
            query = query.where(ResearchDiscoveryRun.id == selected)
        runs = (
            await self.session.scalars(
                query.order_by(ResearchDiscoveryRun.created_at.desc(), ResearchDiscoveryRun.id)
                .limit(request.arguments.limit)
                .offset(request.arguments.offset)
            )
        ).all()
        records = []
        for run in runs:
            records.append(
                EvidenceRecord(
                    id=f"scanner:digest:{run.id}",
                    artifact_type="research_digest",
                    artifact_id=run.id,
                    path="historical_research.digest",
                    workspace_id=context.workspace_id,
                    symbol_id=context.symbol_id,
                    source_id=context.source_id,
                    available_at=run.observation_at,
                    phase="contemporaneous",
                    label="Stored historical digest, created retrospectively at research_created_at",
                    payload={
                        "run_id": str(run.id),
                        "research_cutoff": run.observation_at.isoformat(),
                        "observation_count": run.digest_json.get("observation_count"),
                        "distribution": run.digest_json.get("distribution", {}),
                        "coverage": {
                            key: value
                            for key, value in run.coverage_json.items()
                            if key != "frames"
                        },
                        "limitations": run.digest_json.get("limitations", []),
                        "research_created_at": run.created_at.isoformat(),
                        "url": f"/terminal/research-scanner?workspaceId={context.workspace_id}&runId={run.id}",
                    },
                )
            )
        return records

    async def observations(
        self, request: ToolRequest, referenced_id: UUID | None
    ) -> list[EvidenceRecord]:
        context = self.context
        query = (
            select(HistoricalDiscoveryObservation, ResearchDiscoveryRun)
            .join(
                ResearchDiscoveryRun,
                HistoricalDiscoveryObservation.run_id == ResearchDiscoveryRun.id,
            )
            .where(
                HistoricalDiscoveryObservation.workspace_id == context.workspace_id,
                HistoricalDiscoveryObservation.user_id == self.user_id,
                HistoricalDiscoveryObservation.symbol_id == context.symbol_id,
                HistoricalDiscoveryObservation.source_id == context.source_id,
                HistoricalDiscoveryObservation.observation_at <= context.evidence_cutoff,
                ResearchDiscoveryRun.workspace_id == context.workspace_id,
                ResearchDiscoveryRun.user_id == self.user_id,
                ResearchDiscoveryRun.observation_at <= context.evidence_cutoff,
            )
        )
        selected = referenced_id or request.arguments.discovery_observation_id
        if selected:
            query = query.where(HistoricalDiscoveryObservation.id == selected)
        if request.arguments.discovery_run_id:
            query = query.where(ResearchDiscoveryRun.id == request.arguments.discovery_run_id)
        rows = (
            await self.session.execute(
                query.order_by(
                    HistoricalDiscoveryObservation.observation_at.desc(),
                    HistoricalDiscoveryObservation.id,
                )
                .limit(request.arguments.limit)
                .offset(request.arguments.offset)
            )
        ).all()
        return [
            EvidenceRecord(
                id=f"scanner:observation:{row.id}",
                artifact_type="research_discovery",
                artifact_id=row.id,
                path="historical_research.observation",
                workspace_id=context.workspace_id,
                symbol_id=row.symbol_id,
                source_id=row.source_id,
                available_at=run.observation_at,
                phase="contemporaneous",
                label="Stored descriptive historical research; discovered retrospectively at research_created_at",
                payload={
                    **row.evidence_json,
                    "observation_id": str(row.id),
                    "explanation": row.explanation,
                    "category": row.category,
                    "timeframe": row.timeframe,
                    "research_created_at": row.created_at.isoformat(),
                    "url": f"/terminal/research-scanner?workspaceId={context.workspace_id}&observationId={row.id}",
                },
            )
            for row, run in rows
        ]
