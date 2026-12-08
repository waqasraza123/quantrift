from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.context import bounded_snapshot_context
from app.modules.ai_research.models import ResearchAssessment
from app.modules.ai_research.schemas import (
    AssessmentRequest,
    ContextSelection as EvidenceSelection,
    ResearchContext,
    ResearchMode,
)
from app.modules.data_sources.models import DataSource
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.research_copilot.schemas import ContextSelection, ResolvedContext
from app.modules.symbols.models import Symbol


class SnapshotContextLoader:
    def __init__(self, session: AsyncSession, settings: Settings, workspace_id: UUID) -> None:
        self.session, self.settings, self.workspace_id = session, settings, workspace_id
        self.cache: dict[
            UUID, tuple[MarketResearchSnapshot, ResearchSnapshot, ResearchContext]
        ] = {}

    async def load(
        self, snapshot_id: UUID, mode: ResearchMode, cutoff: datetime | None = None
    ) -> tuple[MarketResearchSnapshot, ResearchSnapshot, ResearchContext]:
        cached = self.cache.get(snapshot_id)
        if (
            cached is not None
            and cached[2].mode == mode
            and (cutoff is None or cached[2].evidence_cutoff == cutoff)
        ):
            return cached
        row = await self.session.scalar(
            select(MarketResearchSnapshot).where(
                MarketResearchSnapshot.id == snapshot_id,
                MarketResearchSnapshot.workspace_id == self.workspace_id,
            )
        )
        if row is None:
            raise AppError(
                404,
                "copilot_snapshot_missing",
                "Historical snapshot is unavailable in this workspace.",
            )
        source = await self.session.scalar(
            select(DataSource).where(
                DataSource.id == row.source_id, DataSource.workspace_id == self.workspace_id
            )
        )
        symbol = await self.session.get(Symbol, row.symbol_id)
        if source is None or symbol is None:
            raise AppError(
                409, "copilot_source_missing", "The historical source or symbol is unavailable."
            )
        snapshot = ResearchSnapshot.model_validate(row.snapshot_json)
        if cutoff is not None and snapshot.observation_at > cutoff:
            raise AppError(
                409,
                "copilot_temporal_context",
                "The referenced snapshot was unavailable at the active cutoff.",
            )
        selected_cutoff = snapshot.observation_at if mode == ResearchMode.AS_OF else cutoff
        if selected_cutoff is None or snapshot.observation_at > selected_cutoff:
            raise AppError(
                409,
                "copilot_temporal_context",
                "The snapshot is outside the selected historical cutoff.",
            )
        request = AssessmentRequest(
            workspace_id=self.workspace_id,
            snapshot_id=snapshot_id,
            request_id=uuid4(),
            mode=mode,
            evidence_cutoff=selected_cutoff,
        )
        policy = EvidenceSelection(
            max_swings_per_frame=4,
            max_patterns_per_frame=6,
            max_facts_per_frame=8,
            max_hypotheses_per_frame=3,
            max_candle_references_per_fact=4,
            max_horizons=2,
            max_baseline_strata=2,
            max_cases_per_experiment=2,
        )
        context = bounded_snapshot_context(
            row,
            snapshot,
            request,
            source.provider,
            symbol.market_type,
            self.settings.research_copilot_max_context_bytes,
            policy,
        )
        self.cache[snapshot_id] = row, snapshot, context
        return self.cache[snapshot_id]

    async def resolve(self, selection: ContextSelection) -> ResolvedContext:
        if selection.snapshot_id is None:
            cutoff = selection.evidence_cutoff or utc_now()
            if cutoff > utc_now():
                raise AppError(
                    422, "copilot_future_cutoff", "Evidence cutoff cannot be in the future."
                )
            return ResolvedContext(
                selection=selection.model_copy(update={"evidence_cutoff": cutoff}),
                workspace_id=self.workspace_id,
                symbol_id=None,
                source_id=None,
                symbol=None,
                exchange=None,
                market_type=None,
                observation_at=None,
                evidence_cutoff=cutoff,
                higher_timeframe=None,
                lower_timeframe=None,
                snapshot_engine_version=None,
                configuration_version=None,
            )
        _, snapshot, context = await self.load(
            selection.snapshot_id, selection.mode, selection.evidence_cutoff
        )
        if (
            selection.mode == ResearchMode.AS_OF
            and selection.evidence_cutoff is not None
            and selection.evidence_cutoff != snapshot.observation_at
        ):
            raise AppError(
                422,
                "copilot_asof_cutoff",
                "As-of cutoff must equal the selected snapshot observation timestamp.",
            )
        if selection.pattern_id and not any(
            pattern.id == selection.pattern_id
            for frame in (snapshot.higher, snapshot.lower)
            for pattern in frame.patterns
        ):
            raise AppError(
                404,
                "copilot_pattern_missing",
                "The selected pattern does not belong to the historical snapshot.",
            )
        if selection.experiment_id:
            experiment = await self.session.scalar(
                select(BacktestExperimentRun).where(
                    BacktestExperimentRun.id == selection.experiment_id,
                    BacktestExperimentRun.workspace_id == self.workspace_id,
                    BacktestExperimentRun.research_identity.is_not(None),
                )
            )
            if experiment is None or experiment.status not in {
                "completed",
                "completed_with_warnings",
            }:
                raise AppError(
                    404,
                    "copilot_experiment_unavailable",
                    "Select an authorized completed historical experiment.",
                )
        if selection.assessment_id:
            report = await self.session.scalar(
                select(ResearchAssessment).where(
                    ResearchAssessment.workspace_id == self.workspace_id,
                    ResearchAssessment.id == selection.assessment_id,
                    ResearchAssessment.snapshot_id == selection.snapshot_id,
                )
            )
            if report is None or report.status != "completed":
                raise AppError(
                    409,
                    "copilot_assessment_unavailable",
                    "Select a completed assessment of this snapshot.",
                )
            saved = ResearchContext.model_validate(report.context_json)
            if saved.evidence_cutoff > context.evidence_cutoff or (
                selection.mode == ResearchMode.AS_OF and saved.mode != ResearchMode.AS_OF
            ):
                raise AppError(
                    409,
                    "copilot_temporal_assessment",
                    "The assessment is ineligible for this research mode or cutoff.",
                )
        return ResolvedContext(
            selection=selection.model_copy(update={"evidence_cutoff": context.evidence_cutoff}),
            workspace_id=self.workspace_id,
            symbol_id=snapshot.symbol_id,
            source_id=snapshot.source_id,
            symbol=snapshot.symbol,
            exchange=context.exchange,
            market_type=context.market_type,
            observation_at=snapshot.observation_at,
            evidence_cutoff=context.evidence_cutoff,
            higher_timeframe=snapshot.higher_timeframe,
            lower_timeframe=snapshot.lower_timeframe,
            snapshot_engine_version=snapshot.engine_version,
            configuration_version=snapshot.configuration_version,
        )


def eligible_memory_context(
    candidate: ResolvedContext, active: ResolvedContext, *, same_context: bool
) -> bool:
    if (
        not same_context
        or candidate.workspace_id != active.workspace_id
        or candidate.selection.mode != active.selection.mode
    ):
        return False
    return (
        candidate.evidence_cutoff <= active.evidence_cutoff
        and candidate.selection.snapshot_id == active.selection.snapshot_id
    )
