from uuid import UUID, uuid4

from sqlalchemy import DateTime, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.ai_research.context import ResearchContextBuilder, research_eligibility
from app.modules.ai_research.models import ResearchAssessment
from app.modules.ai_research.schemas import (
    AssessmentRequest,
    ContextSelection as EvidenceSelection,
    EvidenceRecord,
    ResearchContext,
    ResearchMode,
)
from app.modules.ai_research.service import ResearchAssessmentService
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.market_research.models import MarketResearchOutcome
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.privacy import has_private_information
from app.modules.research_copilot.schemas import (
    ResolvedContext,
    ResearchCandidate,
    ToolArguments,
    ToolName,
    ToolRequest,
    ToolResult,
    SIMULATION_TOOLS,
    NATIVE_TOOLS,
    SCANNER_TOOLS,
)

AI_ARTIFACTS = {"assessment", "specialist", "review", "simulation_review"}


def research_limitations(context: ResearchContext) -> tuple[str, ...]:
    warnings = list(context.limitations)
    warnings.extend(text for finding in context.historical_findings for text in finding.limitations)
    for record in context.evidence:
        nested = record.payload.get("cohort")
        containers = [record.payload, nested] if isinstance(nested, dict) else [record.payload]
        baselines = record.payload.get("baselineComparisons")
        if isinstance(baselines, list):
            containers.extend(item for item in baselines if isinstance(item, dict))
        for container in containers:
            for key in ("warnings", "limitations"):
                values = container.get(key)
                if isinstance(values, list):
                    warnings.extend(value for value in values if isinstance(value, str) and value)
    return tuple(dict.fromkeys(warnings))


class ResearchToolRegistry:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        context: ResolvedContext,
        *,
        allowed_snapshot_ids: frozenset[UUID] | None = None,
        user_id: UUID | None = None,
    ) -> None:
        self.session, self.settings, self.context = session, settings, context
        self.user_id = user_id
        self.loader = SnapshotContextLoader(session, settings, context.workspace_id)
        self.allowed_snapshot_ids = allowed_snapshot_ids or frozenset(
            {context.selection.snapshot_id} if context.selection.snapshot_id else ()
        )
        self.contexts: dict[UUID, ResearchContext] = {}

    async def invoke(self, request: ToolRequest) -> ToolResult:
        if has_private_information(request.model_dump_json()):
            raise AppError(
                422,
                "copilot_private_tool_input",
                "Private information is not an approved research tool argument.",
            )
        result = await self._invoke(request)
        if has_private_information(result.model_dump_json()):
            return ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=(
                    "Retrieved content contained disallowed private information and was withheld.",
                ),
            )
        return result.model_copy(
            update={
                "snapshot_id": request.arguments.snapshot_id or self.context.selection.snapshot_id
            }
        )

    async def _invoke(self, request: ToolRequest) -> ToolResult:
        request = ToolRequest.model_validate(request.model_dump())
        if request.name in SIMULATION_TOOLS:
            from app.modules.paper_lab.copilot import SimulationResearchReader

            return await SimulationResearchReader(
                self.session, self.settings, self.context, self.user_id
            ).invoke(request)
        identifier = request.arguments.snapshot_id or self.context.selection.snapshot_id
        if identifier is None:
            return ToolResult(
                name=request.name,
                status="NOT_FOUND",
                limitations=(
                    "Select an immutable historical snapshot before retrieving QuantRift market evidence.",
                ),
            )
        if identifier != self.context.selection.snapshot_id:
            return ToolResult(
                name=request.name,
                status="CLARIFICATION_REQUIRED",
                limitations=(
                    "The active historical snapshot is unchanged. Select another context explicitly, or compare it using the approved comparison tool.",
                ),
            )
        if identifier not in self.allowed_snapshot_ids:
            raise AppError(
                403,
                "copilot_snapshot_scope",
                "Tool snapshot was not explicitly selected in this authorized research context.",
            )
        if (
            request.name == ToolName.OUTCOMES
            and self.context.selection.mode != ResearchMode.RETROSPECTIVE
        ):
            return ToolResult(
                name=request.name,
                status="TEMPORALLY_UNAVAILABLE",
                limitations=(
                    "Subsequent outcomes require an explicit switch to retrospective mode. No future outcome was retrieved.",
                ),
            )
        try:
            _, snapshot, base = await self.loader.load(
                identifier, self.context.selection.mode, self.context.evidence_cutoff
            )
            self.contexts[identifier] = base
            if request.name in SCANNER_TOOLS or (
                request.name == ToolName.EVIDENCE
                and (request.arguments.evidence_id or "").startswith("scanner:")
            ):
                from app.modules.research_scanner.copilot import ScannerEvidenceReader

                return await ScannerEvidenceReader(
                    self.session, self.settings, self.context, self.user_id
                ).invoke(request)
            if request.name in NATIVE_TOOLS or (
                request.name == ToolName.EVIDENCE
                and (request.arguments.evidence_id or "").startswith("native:")
            ):
                from app.modules.indicator_studio.copilot import NativeEvidenceReader

                return await NativeEvidenceReader(self.session, self.settings).invoke(
                    request, snapshot, identifier, self.context
                )
            if request.name == ToolName.COMPARE:
                return await self.compare(request, identifier, snapshot, base)
            if request.name in {ToolName.ASSESSMENT, ToolName.SPECIALISTS, ToolName.CONTRARIAN}:
                return await self.assessment(request, identifier, base)
            if request.name == ToolName.EXPERIMENTS:
                return await self.experiments(request, snapshot, base)
            if request.name in {ToolName.SUMMARY, ToolName.CASES, ToolName.OUTCOMES}:
                return await self.historical(request, identifier)
            if request.name == ToolName.EVIDENCE:
                record = next(
                    (
                        record
                        for record in base.evidence
                        if record.id == request.arguments.evidence_id
                    ),
                    None,
                )
                if record is None and (
                    request.arguments.assessment_id or self.context.selection.assessment_id
                ):
                    found = await self.assessment(request, identifier, base)
                    record = next(
                        (
                            record
                            for record in found.evidence
                            if record.id == request.arguments.evidence_id
                        ),
                        None,
                    )
                if record is None and (
                    request.arguments.experiment_id or self.context.selection.experiment_id
                ):
                    for name in (ToolName.SUMMARY, ToolName.CASES):
                        found = await self.historical(
                            ToolRequest(
                                name=name,
                                arguments=request.arguments.model_copy(
                                    update={"evidence_id": None, "assessment_id": None}
                                ),
                            ),
                            identifier,
                        )
                        record = next(
                            (
                                item
                                for item in found.evidence
                                if item.id == request.arguments.evidence_id
                            ),
                            None,
                        )
                        if record is not None:
                            break
                if (
                    record is None
                    and request.arguments.evidence_id
                    and request.arguments.evidence_id.startswith(f"pattern:{identifier}:")
                ):
                    record = self.pattern_record(
                        snapshot,
                        base,
                        request.arguments.evidence_id[len(f"pattern:{identifier}:") :],
                    )
                if (
                    record is None
                    and self.context.selection.mode == ResearchMode.RETROSPECTIVE
                    and (request.arguments.evidence_id or "").startswith("outcome:")
                ):
                    found = await self.historical(
                        ToolRequest(name=ToolName.OUTCOMES, arguments=ToolArguments(limit=10)),
                        identifier,
                    )
                    record = next(
                        (
                            item
                            for item in found.evidence
                            if item.id == request.arguments.evidence_id
                        ),
                        None,
                    )
                return ToolResult(
                    name=request.name,
                    status="AVAILABLE" if record else "NOT_FOUND",
                    evidence=(record,) if record else (),
                    limitations=()
                    if record
                    else (
                        "The exact evidence reference is not available in this authorized bounded context.",
                    ),
                )
            records = base.evidence
            if request.name in {ToolName.STRUCTURE, ToolName.MOMENTUM, ToolName.VOLUME}:
                records = tuple(
                    record
                    for record in records
                    if record.artifact_type == "snapshot"
                    or (
                        record.artifact_type == "snapshot_evidence"
                        and record.payload.get("kind") == "contradiction"
                    )
                )
            elif request.name == ToolName.PATTERN:
                selected = request.arguments.pattern_id or self.context.selection.pattern_id
                records = tuple(
                    record
                    for record in records
                    if record.artifact_type == "pattern"
                    and (selected is None or record.id.endswith(":" + selected))
                )
                records = records[: request.arguments.limit]
                if selected and not records:
                    exact = self.pattern_record(snapshot, base, selected)
                    records = (exact,) if exact else ()
            return ToolResult(
                name=request.name,
                status="AVAILABLE" if records else "NOT_FOUND",
                evidence=records,
                limitations=base.limitations,
            )
        except AppError as error:
            if error.status_code in {403, 401}:
                raise
            status = (
                "NOT_FOUND"
                if error.status_code == 404
                else "BUDGET_EXCEEDED"
                if "limit" in error.code or "large" in error.code
                else "TEMPORALLY_UNAVAILABLE"
                if "temporal" in error.code or "future" in error.code
                else "INCOMPATIBLE"
            )
            return ToolResult(name=request.name, status=status, limitations=(error.message,))

    @staticmethod
    def pattern_record(
        snapshot: ResearchSnapshot, context: ResearchContext, identifier: str
    ) -> EvidenceRecord | None:
        for frame_name, frame in (("higher", snapshot.higher), ("lower", snapshot.lower)):
            for pattern in frame.patterns:
                if pattern.id == identifier:
                    return EvidenceRecord(
                        id=f"pattern:{context.snapshot_id}:{pattern.id}",
                        artifact_type="pattern",
                        artifact_id=context.snapshot_id,
                        path=f"{frame_name}.patterns.{pattern.id}",
                        workspace_id=context.workspace_id,
                        symbol_id=context.symbol_id,
                        source_id=context.source_id,
                        available_at=pattern.first_observable_at,
                        phase="contemporaneous",
                        label=pattern.kind,
                        payload=pattern.model_dump(mode="json"),
                    )
        return None

    async def historical(self, request: ToolRequest, snapshot_id: UUID) -> ToolResult:
        if request.name == ToolName.OUTCOMES:
            base = self.contexts[snapshot_id]
            outcomes = (
                await self.session.scalars(
                    select(MarketResearchOutcome)
                    .where(
                        MarketResearchOutcome.workspace_id == self.context.workspace_id,
                        MarketResearchOutcome.snapshot_id == snapshot_id,
                        MarketResearchOutcome.evaluated_at <= self.context.evidence_cutoff,
                    )
                    .order_by(MarketResearchOutcome.horizon_candles, MarketResearchOutcome.id)
                    .limit(request.arguments.limit)
                )
            ).all()
            records = tuple(
                EvidenceRecord(
                    id=f"outcome:{row.id}",
                    artifact_type="outcome",
                    artifact_id=row.id,
                    path="result_json",
                    workspace_id=self.context.workspace_id,
                    symbol_id=base.symbol_id,
                    source_id=base.source_id,
                    available_at=row.evaluated_at,
                    phase="subsequent",
                    label="Separately evaluated subsequent historical outcome",
                    payload={
                        "evaluationVersion": row.evaluation_version,
                        "horizonCandles": row.horizon_candles,
                        "result": row.result_json,
                    },
                )
                for row in outcomes
            )
            return ToolResult(
                name=request.name,
                status="AVAILABLE" if records else "INSUFFICIENT_DATA",
                evidence=records,
                limitations=(
                    "Outcomes are hindsight observations, not original research features or forecasts. Missing horizons are not neutral results.",
                ),
            )
        experiment = request.arguments.experiment_id or self.context.selection.experiment_id
        if request.name in {ToolName.SUMMARY, ToolName.CASES} and experiment is None:
            return ToolResult(
                name=request.name,
                status="CLARIFICATION_REQUIRED",
                limitations=(
                    "Select a completed compatible experiment from the compatible research list; no experiment is launched automatically.",
                ),
            )
        builder = ResearchContextBuilder(
            self.session, self.settings.research_copilot_max_context_bytes, self.settings
        )
        builder.selection = EvidenceSelection(
            max_swings_per_frame=4,
            max_patterns_per_frame=6,
            max_facts_per_frame=8,
            max_horizons=2,
            max_baseline_strata=2,
            max_cases_per_experiment=min(3, request.arguments.limit),
            max_candle_references_per_fact=4,
        )
        selection = AssessmentRequest(
            workspace_id=self.context.workspace_id,
            snapshot_id=snapshot_id,
            request_id=uuid4(),
            mode=self.context.selection.mode,
            evidence_cutoff=self.context.evidence_cutoff
            if self.context.selection.mode == ResearchMode.RETROSPECTIVE
            else None,
            experiment_ids=(experiment,) if experiment else (),
        )
        context = await builder.build(selection)
        kinds = {
            ToolName.SUMMARY: {"experiment"},
            ToolName.CASES: {"historical_case"},
            ToolName.OUTCOMES: {"outcome"},
        }[request.name]
        records = tuple(record for record in context.evidence if record.artifact_type in kinds)
        statuses = {finding.status for finding in context.historical_findings}
        status = (
            "AVAILABLE"
            if records
            else "TEMPORALLY_UNAVAILABLE"
            if "TEMPORALLY_UNAVAILABLE" in statuses
            else "INCOMPATIBLE"
            if "INCOMPATIBLE_RESEARCH" in statuses
            else "INSUFFICIENT_DATA"
        )
        if records and "INSUFFICIENT_SAMPLE" in statuses and "AVAILABLE" not in statuses:
            status = "INSUFFICIENT_DATA"
        limits = research_limitations(context)
        return ToolResult(name=request.name, status=status, evidence=records, limitations=limits)

    async def experiments(
        self, request: ToolRequest, snapshot: ResearchSnapshot, base: ResearchContext
    ) -> ToolResult:
        run = BacktestExperimentRun
        rows = (
            await self.session.execute(
                select(
                    run.id,
                    run.name,
                    run.status,
                    run.research_identity,
                    run.filters_json,
                    run.research_state_json["completedAt"].astext,
                )
                .where(
                    run.workspace_id == self.context.workspace_id,
                    run.research_identity.is_not(None),
                    run.status.in_(["completed", "completed_with_warnings"]),
                    run.filters_json["series"].contains(
                        [{"symbolId": str(snapshot.symbol_id), "sourceId": str(snapshot.source_id)}]
                    ),
                )
                .order_by(run.created_at.desc(), run.id)
                .limit(request.arguments.limit)
            )
        ).all()
        candidates = []
        for row in rows:
            candidate = BacktestExperimentRun(
                id=row[0],
                workspace_id=self.context.workspace_id,
                status=row[2],
                research_identity=row[3],
                filters_json=row[4],
                research_state_json={"completedAt": row[5]},
            )
            status, _ = research_eligibility(candidate, snapshot, base)
            candidates.append(ResearchCandidate(id=row[0], label=row[1], status=status))
        return ToolResult(
            name=request.name,
            status="AVAILABLE"
            if any(item.status == "AVAILABLE" for item in candidates)
            else "INSUFFICIENT_DATA",
            candidates=tuple(candidates),
            limitations=(
                "Metadata compatibility is checked here; read the selected cohort for sample quality. No experiment is launched or selected for favorable outcomes.",
            ),
        )

    async def assessment(
        self, request: ToolRequest, snapshot_id: UUID, base: ResearchContext
    ) -> ToolResult:
        identifier = request.arguments.assessment_id or self.context.selection.assessment_id
        if identifier is None:
            query = select(ResearchAssessment.id).where(
                ResearchAssessment.workspace_id == self.context.workspace_id,
                ResearchAssessment.snapshot_id == snapshot_id,
                ResearchAssessment.status == "completed",
                ResearchAssessment.context_json["evidence_cutoff"].astext.cast(
                    DateTime(timezone=True)
                )
                <= self.context.evidence_cutoff,
            )
            if self.context.selection.mode == ResearchMode.AS_OF:
                query = query.where(ResearchAssessment.context_json["mode"].astext == "as_of")
            identifier = await self.session.scalar(
                query.order_by(ResearchAssessment.created_at.desc(), ResearchAssessment.id).limit(1)
            )
        if identifier is None:
            return ToolResult(
                name=request.name,
                status="NOT_FOUND",
                limitations=(
                    "No completed reviewed assessment was selected or found; no new assessment is generated.",
                ),
            )
        manager = ResearchAssessmentService(self.session, self.settings)
        run = await manager.get(self.context.workspace_id, identifier)
        if run.snapshot_id != snapshot_id or run.status != "completed":
            return ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=(
                    "Only a completed assessment of the selected immutable snapshot is eligible.",
                ),
            )
        report = await manager.read(run)
        if report.context.evidence_cutoff > self.context.evidence_cutoff or (
            self.context.selection.mode == ResearchMode.AS_OF
            and report.context.mode != ResearchMode.AS_OF
        ):
            return ToolResult(
                name=request.name,
                status="TEMPORALLY_UNAVAILABLE",
                limitations=(
                    "This saved assessment contains evidence ineligible for the selected mode or cutoff.",
                ),
            )
        key, payload = (
            (
                "specialist",
                {"specialists": [item.model_dump(mode="json") for item in report.specialists]},
            )
            if request.name == ToolName.SPECIALISTS
            else (
                "review",
                {
                    "contrarian": report.contrarian.model_dump(mode="json")
                    if report.contrarian
                    else None,
                    "reviewer": report.reviewer.model_dump(mode="json")
                    if report.reviewer
                    else None,
                    "validation": report.validation.model_dump(mode="json")
                    if report.validation
                    else None,
                },
            )
            if request.name == ToolName.CONTRARIAN
            else (
                "assessment",
                {
                    "assessment": report.assessment.model_dump(mode="json")
                    if report.assessment
                    else None
                },
            )
        )
        record = EvidenceRecord(
            id=f"{key}:{run.id}",
            artifact_type=key,
            artifact_id=run.id,
            path=key,
            workspace_id=self.context.workspace_id,
            symbol_id=base.symbol_id,
            source_id=base.source_id,
            available_at=report.context.evidence_cutoff,
            phase="subsequent"
            if report.context.evidence_cutoff > base.observation_at
            else "contemporaneous",
            label="Reviewed AI interpretation; not an authoritative market measurement",
            payload=payload,
        )
        eligible = tuple(
            item
            for item in report.context.evidence
            if item.available_at <= self.context.evidence_cutoff
            and (
                self.context.selection.mode == ResearchMode.RETROSPECTIVE
                or item.phase == "contemporaneous"
            )
        )
        return ToolResult(
            name=request.name,
            status="AVAILABLE",
            evidence=(*eligible, record),
            limitations=research_limitations(report.context),
        )

    async def compare(
        self,
        request: ToolRequest,
        snapshot_id: UUID,
        snapshot: ResearchSnapshot,
        base: ResearchContext,
    ) -> ToolResult:
        other = request.arguments.other_snapshot_id
        if other is None or other not in self.allowed_snapshot_ids:
            return ToolResult(
                name=request.name,
                status="CLARIFICATION_REQUIRED",
                limitations=(
                    "Choose a previously selected eligible historical snapshot to compare; identifiers are never guessed.",
                ),
            )
        _, candidate, second = await self.loader.load(
            other, self.context.selection.mode, self.context.evidence_cutoff
        )
        self.contexts[other] = second
        compatible = (
            snapshot.configuration == candidate.configuration
            and snapshot.engine_version == candidate.engine_version
            and base.exchange == second.exchange
            and base.market_type == second.market_type
        )
        if not compatible:
            return ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=(
                    "Timeframe, calculation configuration, engine and exchange/market contracts must match before comparing measurements.",
                ),
            )
        records = tuple(
            item
            for context in (base, second)
            for item in context.evidence
            if item.artifact_type == "snapshot"
            or (
                item.artifact_type == "snapshot_evidence"
                and item.payload.get("kind") == "contradiction"
            )
        )
        return ToolResult(
            name=request.name,
            status="AVAILABLE",
            evidence=records,
            findings=(
                "The stored feature contracts are compatible for side-by-side comparison; no observations or statistics were pooled.",
            ),
            limitations=(
                "Absolute prices and MACD values depend on symbol and price scale. PPO and deviations are normalized observations, not forecasts.",
            ),
        )
