from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.backtest_experiments.research.features import snapshot_features
from app.modules.backtest_experiments.research.models import (
    ResearchExperimentObservation,
    ResearchExperimentOutcomeReference,
)
from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.backtest_experiments.research.service import (
    HistoricalResearchService,
    content_identity,
)
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.outcomes import ResearchOutcomeService
from app.modules.market_research.schemas import ResearchOutcomeCreate, ResearchSnapshotCreate
from app.modules.market_research.service import MarketResearchService
from app.modules.timeframe_aggregation.aggregator import ceil_to_boundary
from app.modules.walk_forward_validation.research import partition_for


async def replay_observation(
    service: HistoricalResearchService,
    request: ResearchExperimentCreate,
    metadata: list[dict[str, object]],
    ordinal: int,
    run_id: UUID,
    market_service: MarketResearchService | None = None,
) -> tuple[ResearchExperimentObservation, list[ResearchExperimentOutcomeReference], str]:
    series_index, timestamp_index = divmod(ordinal, request.observations_per_series)
    selection = request.series[series_index]
    lower_duration = timeframe_duration(request.research_configuration.lower_timeframe)
    observed_at = request.start_at + lower_duration * request.cadence_candles * timestamp_index
    snapshot = None
    reason = None
    try:
        market_service = market_service or MarketResearchService(service.session, service.settings)
        snapshot = await market_service.create(
            ResearchSnapshotCreate(
                workspace_id=request.workspace_id,
                symbol_id=selection.symbol_id,
                source_id=selection.source_id,
                observation_at=observed_at,
                configuration=request.research_configuration,
            )
        )
    except AppError as error:
        if error.code != "research_inputs_changed":
            raise
        reason = error.code
    features: dict[str, object] = {
        "quality": "INCOMPLETE",
        "symbol_id": str(selection.symbol_id),
        "source_id": str(selection.source_id),
    }
    if snapshot is not None:
        features = snapshot_features(snapshot.snapshot, metadata[series_index], request)
        if features["quality"] != "READY":
            reason = "snapshot_data_quality"
    observation = ResearchExperimentObservation(
        workspace_id=request.workspace_id,
        experiment_id=run_id,
        ordinal=ordinal,
        snapshot_id=snapshot.id if snapshot else None,
        symbol_id=selection.symbol_id,
        source_id=selection.source_id,
        observed_at=observed_at,
        features_json=features,
        exclusion_reason=reason,
    )
    service.session.add(observation)
    await service.session.flush()
    references = []
    for horizon in request.horizons_minutes:
        references.append(await evaluate_horizon(service.session, request, observation, horizon))
    fingerprint = content_identity(
        {
            "ordinal": ordinal,
            "snapshotId": str(observation.snapshot_id) if observation.snapshot_id else None,
            "inputHash": features.get("snapshot_input_hash"),
            "exclusion": reason,
            "outcomes": [
                {
                    "horizon": ref.horizon_minutes,
                    "outcomeId": str(ref.outcome_id) if ref.outcome_id else None,
                    "status": ref.status,
                    "reason": ref.exclusion_reason,
                }
                for ref in references
            ],
        }
    )
    return observation, references, fingerprint


async def evaluate_horizon(
    session: AsyncSession,
    request: ResearchExperimentCreate,
    observation: ResearchExperimentObservation,
    horizon: int,
) -> ResearchExperimentOutcomeReference:
    duration = timeframe_duration(request.research_configuration.lower_timeframe)
    end = ceil_to_boundary(observation.observed_at, duration) + timedelta(minutes=horizon)
    partition = partition_for(observation.observed_at, request)
    outcome_id = None
    if observation.exclusion_reason is not None:
        status, reason = "excluded", observation.exclusion_reason
    elif end > partition.window_end:
        status, reason = "excluded", "outcome_crosses_partition"
    elif end > request.data_cutoff_at:
        status, reason = "insufficient_data", "outcome_not_mature_at_cutoff"
    elif observation.snapshot_id is None:
        status, reason = "excluded", "snapshot_unavailable"
    else:
        try:
            result = await ResearchOutcomeService(session).evaluate(
                request.workspace_id,
                observation.snapshot_id,
                ResearchOutcomeCreate(
                    horizon_candles=int(timedelta(minutes=horizon) // duration),
                    evaluated_at=request.data_cutoff_at,
                ),
                request.outcome_definition,
            )
            outcome_id, status, reason = result.id, "eligible", None
        except AppError as error:
            if error.code not in {
                "research_outcome_incomplete",
                "research_outcome_conflicted",
                "research_outcome_not_mature",
                "research_snapshot_incomplete",
            }:
                raise
            status, reason = "insufficient_data", error.code
    reference = ResearchExperimentOutcomeReference(
        workspace_id=request.workspace_id,
        observation_id=observation.id,
        outcome_id=outcome_id,
        horizon_minutes=horizon,
        outcome_end_at=end,
        status=status,
        exclusion_reason=reason,
    )
    session.add(reference)
    await session.flush()
    return reference
