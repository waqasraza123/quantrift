from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.ai_research.schemas import EvidenceRecord
from app.modules.indicator_studio.service import verify_evidence_inputs
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.research_copilot.schemas import ResolvedContext, ToolName, ToolRequest, ToolResult


class NativeEvidenceReader:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session, self.settings = session, settings

    async def invoke(
        self,
        request: ToolRequest,
        snapshot: ResearchSnapshot,
        identifier: UUID,
        context: ResolvedContext,
    ) -> ToolResult:
        native = snapshot.native_indicator_evidence
        if not self.settings.native_indicator_studio_enabled or native is None:
            return ToolResult(
                name=request.name,
                status="NOT_FOUND",
                limitations=(
                    "No enabled saved native indicator evidence exists for this observation.",
                ),
            )
        if (
            native.observation_at != snapshot.observation_at
            or native.observation_at > context.evidence_cutoff
        ):
            return ToolResult(
                name=request.name,
                status="TEMPORALLY_UNAVAILABLE",
                limitations=(
                    "Native evidence is outside the explicitly selected historical context.",
                ),
            )
        if any(
            dataset.symbol_id != snapshot.symbol_id or dataset.source_id != snapshot.source_id
            for dataset in native.datasets
        ):
            return ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=("Native input identities do not match the selected snapshot.",),
            )
        await verify_evidence_inputs(self.session, context.workspace_id, native)
        prefix = f"native:{identifier}:"
        records: list[EvidenceRecord] = []

        def add(suffix: str, label: str, payload: dict[str, object]) -> None:
            records.append(
                EvidenceRecord(
                    id=prefix + suffix,
                    artifact_type="snapshot",
                    artifact_id=identifier,
                    path="native_indicator_evidence." + suffix,
                    workspace_id=context.workspace_id,
                    symbol_id=snapshot.symbol_id,
                    source_id=snapshot.source_id,
                    available_at=native.observation_at,
                    phase="contemporaneous",
                    label=label,
                    payload=payload,
                )
            )

        for item in native.indicators:
            if (
                request.arguments.indicator_id
                and item.indicator_id != request.arguments.indicator_id
            ):
                continue
            if (
                request.arguments.indicator_instance_id
                and item.instance_id != request.arguments.indicator_instance_id
            ):
                continue
            add(
                f"indicator:{item.instance_id}",
                f"{item.indicator_id}: saved historical reading",
                {
                    "instanceId": str(item.instance_id),
                    "indicatorId": item.indicator_id,
                    "calculationVersion": item.calculation_version,
                    "parameters": item.parameters,
                    "status": item.status,
                    "readings": [value.model_dump(mode="json") for value in item.readings],
                    "explanation": item.explanation,
                    "observationAt": native.observation_at.isoformat(),
                    "timeframe": native.configuration.get("timeframe"),
                },
            )
            add(
                f"definition:{item.instance_id}",
                f"{item.indicator_id}: versioned definition",
                {
                    "definition": item.definition,
                    "parameters": item.parameters,
                    "instanceId": str(item.instance_id),
                },
            )
        for index, regime in enumerate(native.regimes):
            add(f"regime:{index}", "Native completed-timeframe historical regime", dict(regime))
        for zone in native.zones:
            add("zone:" + str(zone.get("id")), "Confirmed-pivot historical price zone", dict(zone))
        for index, swing in enumerate(native.swings):
            add(
                f"swing:{index}",
                "Confirmed historical swing; availability differs from event time",
                dict(swing),
            )
        for index, pattern in enumerate(native.patterns):
            add(
                f"comparison:{index}",
                "Historical structure or oscillator comparison",
                dict(pattern),
            )
        kinds = {
            ToolName.NATIVE_DEFINITIONS: ("definition:",),
            ToolName.NATIVE_READINGS: ("indicator:",),
            ToolName.NATIVE_REGIMES: ("regime:",),
            ToolName.NATIVE_ZONES: ("zone:",),
            ToolName.NATIVE_STRUCTURE: ("swing:", "comparison:"),
        }
        if request.name == ToolName.EVIDENCE:
            selected = tuple(item for item in records if item.id == request.arguments.evidence_id)
        else:
            selected = tuple(
                item for item in records if item.id[len(prefix) :].startswith(kinds[request.name])
            )
            selected = selected[
                request.arguments.offset : request.arguments.offset + request.arguments.limit
            ]
        result = ToolResult(
            name=request.name,
            status="AVAILABLE" if selected else "NOT_FOUND",
            evidence=selected,
            limitations=native.limitations
            + (
                "Historical readings are descriptive. Phase 2 comparison formulas retain their original version; native versions are explicit.",
            ),
        )
        if (
            len(result.model_dump_json().encode())
            > self.settings.research_copilot_max_context_bytes
        ):
            return ToolResult(
                name=request.name,
                status="BUDGET_EXCEEDED",
                limitations=("Request fewer indicator observations.",),
            )
        return result
