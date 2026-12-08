from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from app.core.errors import AppError
from app.modules.backtest_experiments.research.models import (
    ResearchExperimentObservation,
    ResearchExperimentOutcomeReference,
)
from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.backtest_experiments.research.service import HistoricalResearchService
from app.modules.candles.models import Candle
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.fingerprint import research_input_hash
from app.modules.market_research.models import MarketResearchOutcome
from app.modules.market_research.schemas import ResearchSnapshot, ResearchSnapshotCreate
from app.modules.market_research.service import MarketResearchService
from app.modules.timeframe_aggregation.aggregator import ceil_to_boundary


def chart_candle(row: Candle) -> dict[str, object]:
    return {
        "id": str(row.id),
        "timestamp": row.timestamp.isoformat(),
        "open": str(row.open),
        "high": str(row.high),
        "low": str(row.low),
        "close": str(row.close),
        "volume": str(row.volume) if row.volume is not None else None,
        "isFinal": row.is_final,
        "qualityScore": None,
    }


async def observation_charts(
    service: HistoricalResearchService,
    workspace_id: UUID,
    run_id: UUID,
    observation_id: UUID,
    horizon_minutes: int,
) -> dict[str, object]:
    run = await service.get(workspace_id, run_id)
    observation = await service.session.scalar(
        select(ResearchExperimentObservation).where(
            ResearchExperimentObservation.id == observation_id,
            ResearchExperimentObservation.workspace_id == workspace_id,
            ResearchExperimentObservation.experiment_id == run.id,
        )
    )
    if observation is None or observation.snapshot_id is None:
        raise AppError(404, "research_observation_not_found", "Research observation is unavailable")
    market = MarketResearchService(service.session, service.settings)
    record = await market.repository.get(workspace_id, observation.snapshot_id)
    if record is None:
        raise AppError(404, "research_snapshot_not_found", "Research snapshot is unavailable")
    snapshot = ResearchSnapshot.model_validate(record.snapshot_json)
    request = ResearchExperimentCreate.model_validate(run.filters_json["request"])
    rows, conflicts, taker_buy = await market.load_inputs(
        ResearchSnapshotCreate(
            workspace_id=workspace_id,
            symbol_id=snapshot.symbol_id,
            source_id=snapshot.source_id,
            observation_at=snapshot.observation_at,
            configuration=snapshot.configuration,
        )
    )
    if research_input_hash(rows, conflicts, taker_buy) != snapshot.input_hash:
        raise AppError(
            409,
            "research_chart_history_changed",
            "Original candle history changed; the immutable snapshot remains inspectable but its chart is withheld",
        )
    lower = [row for row in rows if row.timeframe == snapshot.lower_timeframe]
    joined = await service.session.execute(
        select(ResearchExperimentOutcomeReference, MarketResearchOutcome)
        .outerjoin(
            MarketResearchOutcome,
            (MarketResearchOutcome.id == ResearchExperimentOutcomeReference.outcome_id)
            & (MarketResearchOutcome.workspace_id == workspace_id),
        )
        .where(
            ResearchExperimentOutcomeReference.workspace_id == workspace_id,
            ResearchExperimentOutcomeReference.observation_id == observation.id,
            ResearchExperimentOutcomeReference.horizon_minutes == horizon_minutes,
        )
    )
    pair = joined.one_or_none()
    if pair is None:
        raise AppError(404, "research_horizon_not_found", "Horizon is not part of this experiment")
    reference, outcome = pair
    duration = timeframe_duration(request.research_configuration.lower_timeframe)
    future: list[Candle] = []
    future_warning = reference.exclusion_reason
    if outcome is not None:
        start = ceil_to_boundary(snapshot.observation_at, duration)
        future = await market.candles.fetch_window(
            workspace_id,
            snapshot.symbol_id,
            snapshot.lower_timeframe,
            start,
            start + timedelta(minutes=horizon_minutes) - duration,
            snapshot.source_id,
        )
        expected_hash = outcome.result_json.get("futureInputHash")
        if expected_hash is None or research_input_hash(future, {}, {}) != expected_hash:
            future, future_warning = (
                [],
                "Future candle history changed; the stored outcome remains unchanged and its chart is withheld.",
            )
    return {
        "snapshotId": str(record.id),
        "observationAt": snapshot.observation_at.isoformat(),
        "timeframe": snapshot.lower_timeframe,
        "originalCandles": [chart_candle(row) for row in lower],
        "futureCandles": [chart_candle(row) for row in future],
        "outcomeEndAt": reference.outcome_end_at.isoformat(),
        "outcomeStatus": reference.status,
        "futureWarning": future_warning,
        "outcome": outcome.result_json if outcome is not None else None,
        "boundary": "Original observations and subsequent outcome candles are separate; future candles are never part of the original research window.",
    }
