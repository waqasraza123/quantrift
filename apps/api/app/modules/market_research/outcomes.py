from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.candle_ingestion_performance.models import CandleIngestionConflict
from app.modules.candles.quality import CandleQualityInput, calculate_candle_quality
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.models import MarketResearchOutcome
from app.modules.market_research.quality import invalid_candle_ids
from app.modules.market_research.repository import MarketResearchRepository
from app.modules.market_research.schemas import (
    ResearchOutcomeCreate,
    ResearchOutcomeRead,
    ResearchSnapshot,
)
from app.modules.outcomes.research import RESEARCH_OUTCOME_VERSION, evaluate_research_outcomes
from app.modules.outcomes.research_statistics import (
    ResearchOutcomeDefinition,
    evaluate_statistical_outcomes,
)
from app.modules.timeframe_aggregation.aggregator import ceil_to_boundary


class ResearchOutcomeService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = MarketResearchRepository(session)

    async def evaluate(
        self,
        workspace_id: UUID,
        snapshot_id: UUID,
        payload: ResearchOutcomeCreate,
        definition: ResearchOutcomeDefinition | None = None,
    ) -> ResearchOutcomeRead:
        record = await self.repository.get(workspace_id, snapshot_id)
        if record is None:
            raise AppError(404, "research_snapshot_not_found", "Research snapshot not found")
        snapshot = ResearchSnapshot.model_validate(record.snapshot_json)
        if snapshot.lower.quality.status != "READY" or snapshot.higher.quality.status != "READY":
            raise AppError(
                409,
                "research_snapshot_incomplete",
                "Incomplete research cannot receive outcome labels",
            )
        duration = timeframe_duration(Timeframe(snapshot.lower_timeframe))
        start = ceil_to_boundary(snapshot.observation_at, duration)
        end = start + duration * (payload.horizon_candles - 1)
        if payload.evaluated_at > utc_now() or payload.evaluated_at < end + duration:
            raise AppError(
                422,
                "research_outcome_not_mature",
                "Outcome timestamp must include the full finalized horizon "
                "and cannot be in the future",
            )
        version = definition.identity if definition else RESEARCH_OUTCOME_VERSION
        key = f"research-outcome:{workspace_id}:{snapshot_id}:{payload.horizon_candles}:{version}"
        await self.session.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
        )
        existing = await self.repository.outcome(
            workspace_id, snapshot_id, payload.horizon_candles, version
        )
        if existing is not None:
            return self.read(existing)
        future = await CandleRepository(self.session).fetch_window(
            workspace_id,
            snapshot.symbol_id,
            snapshot.lower_timeframe,
            start,
            end,
            snapshot.source_id,
        )
        quality = calculate_candle_quality(
            [
                CandleQualityInput(timestamp=candle.timestamp, is_final=candle.is_final)
                for candle in future
            ],
            Timeframe(snapshot.lower_timeframe),
            start,
            end,
        )
        if (
            quality.missing_candles
            or quality.duplicate_candles
            or len(future) != payload.horizon_candles
            or invalid_candle_ids(future, Timeframe(snapshot.lower_timeframe))
        ):
            raise AppError(
                409, "research_outcome_incomplete", "Future finalized candle horizon is incomplete"
            )
        conflict = await self.session.scalar(
            select(CandleIngestionConflict.id)
            .where(
                CandleIngestionConflict.workspace_id == workspace_id,
                CandleIngestionConflict.symbol_id == snapshot.symbol_id,
                CandleIngestionConflict.source_id == snapshot.source_id,
                CandleIngestionConflict.timeframe == snapshot.lower_timeframe,
                CandleIngestionConflict.timestamp.between(start, end),
                CandleIngestionConflict.conflict_type == "final_conflict",
            )
            .limit(1)
        )
        if conflict is not None:
            raise AppError(
                409,
                "research_outcome_conflicted",
                "Future horizon contains a conflicting finalized candle",
            )
        outcome = MarketResearchOutcome(
            workspace_id=workspace_id,
            snapshot_id=snapshot_id,
            horizon_candles=payload.horizon_candles,
            evaluated_at=payload.evaluated_at,
            evaluation_version=version,
            result_json=(
                evaluate_statistical_outcomes(snapshot, future, definition)
                if definition
                else evaluate_research_outcomes(snapshot, future)
            ),
        )
        self.session.add(outcome)
        await self.session.flush()
        return self.read(outcome)

    @staticmethod
    def read(record: MarketResearchOutcome) -> ResearchOutcomeRead:
        return ResearchOutcomeRead(
            id=record.id,
            evaluation_version=record.evaluation_version,
            snapshot_id=record.snapshot_id,
            horizon_candles=record.horizon_candles,
            evaluated_at=record.evaluated_at,
            result=record.result_json,
            created_at=record.created_at,
        )
