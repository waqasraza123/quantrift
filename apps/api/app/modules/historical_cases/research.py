from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.features import snapshot_features
from app.modules.backtest_experiments.research.models import (
    ResearchExperimentObservation,
    ResearchExperimentOutcomeReference,
)
from app.modules.backtest_experiments.research.schemas import (
    ResearchCaseSearch,
    ResearchExperimentCreate,
)
from app.modules.historical_cases.similarity import (
    CaseSimilarityResult,
    weighted_match,
    weighted_overlap,
)
from app.modules.market_research.models import MarketResearchOutcome, MarketResearchSnapshot
from app.modules.market_research.schemas import ResearchSnapshot


def research_similarity(
    source: dict[str, object], candidate: dict[str, object]
) -> CaseSimilarityResult:
    categorical = (
        "symbol",
        "timeframes",
        "trend",
        "volatility",
        "volume_condition",
        "price_deviation",
        "configuration_version",
    )
    sets = ("pattern_type", "rsi_condition", "macd_condition", "ppo_condition")
    checks = [weighted_match(name, 1.0, source, candidate, name) for name in categorical]
    checks.extend(weighted_overlap(name, 1.0, source, candidate, name) for name in sets)
    available = [
        item
        for item in checks
        if item.source_value is not None and item.candidate_value is not None
    ]
    total = sum((Decimal(str(item.score)) for item in available), Decimal(0))
    denominator = Decimal(len(available))
    reasons = [item.matched_reason for item in available if item.matched_reason is not None]
    differences = [item.differing_reason for item in available if item.differing_reason is not None]
    a, b = source.get("price_z"), candidate.get("price_z")
    if a is not None and b is not None:
        a_value, b_value = Decimal(str(a)), Decimal(str(b))
        if a_value.is_finite() and b_value.is_finite():
            distance = abs(a_value - b_value)
            total += 1 / (1 + distance)
            denominator += 1
            reasons.append(f"price Z-score absolute distance: {distance}")
    return CaseSimilarityResult(
        score=(total / denominator).quantize(Decimal("0.0001")) if denominator else Decimal(0),
        matched_reasons=reasons,
        differing_reasons=differences,
    )


async def research_cases(
    session: AsyncSession,
    settings: Settings,
    workspace_id: UUID,
    run: BacktestExperimentRun,
    payload: ResearchCaseSearch,
) -> dict[str, object]:
    record = await session.scalar(
        select(MarketResearchSnapshot).where(
            MarketResearchSnapshot.id == payload.snapshot_id,
            MarketResearchSnapshot.workspace_id == workspace_id,
        )
    )
    if record is None:
        raise AppError(404, "research_snapshot_not_found", "Research snapshot not found")
    request = ResearchExperimentCreate.model_validate(run.filters_json["request"])
    source = ResearchSnapshot.model_validate(record.snapshot_json)
    if (
        source.configuration != request.research_configuration
        or source.engine_version != run.filters_json.get("engineVersion")
    ):
        raise AppError(
            409,
            "incompatible_research_configuration",
            "Case query configuration must match the experiment",
        )
    metadata = run.filters_json.get("series")
    selected_metadata = (
        next(
            (
                item
                for item in metadata
                if isinstance(item, dict)
                and item.get("sourceId") == str(source.source_id)
                and item.get("symbolId") == str(source.symbol_id)
            ),
            None,
        )
        if isinstance(metadata, list)
        else None
    )
    if selected_metadata is None:
        raise AppError(
            409,
            "incompatible_research_source",
            "Case query must belong to a selected experiment series",
        )
    source_features = snapshot_features(source, selected_metadata, request)
    if source_features["quality"] != "READY":
        raise AppError(
            409, "research_case_incomplete", "Case similarity requires complete research features"
        )
    observation = ResearchExperimentObservation
    candidates = list(
        (
            await session.scalars(
                select(observation)
                .where(
                    observation.workspace_id == workspace_id,
                    observation.experiment_id == run.id,
                    observation.symbol_id == source.symbol_id,
                    observation.source_id == source.source_id,
                    observation.snapshot_id.is_not(None),
                    observation.observed_at < source.observation_at,
                    observation.exclusion_reason.is_(None),
                )
                .order_by(observation.observed_at.desc(), observation.id)
                .limit(settings.historical_research_case_candidates)
            )
        ).all()
    )
    ranked = sorted(
        (
            (research_similarity(source_features, candidate.features_json), candidate)
            for candidate in candidates
        ),
        key=lambda item: (-item[0].score, item[1].observed_at, str(item[1].id)),
    )[: payload.limit]
    ids = [candidate.id for _, candidate in ranked]
    outcomes: dict[UUID, list[dict[str, object]]] = {}
    if ids:
        reference, outcome = ResearchExperimentOutcomeReference, MarketResearchOutcome
        rows = (
            await session.execute(
                select(
                    reference.observation_id,
                    reference.horizon_minutes,
                    reference.status,
                    reference.exclusion_reason,
                    reference.outcome_end_at,
                    outcome.id,
                    outcome.result_json,
                )
                .outerjoin(
                    outcome,
                    (outcome.id == reference.outcome_id) & (outcome.workspace_id == workspace_id),
                )
                .where(reference.workspace_id == workspace_id, reference.observation_id.in_(ids))
                .order_by(reference.observation_id, reference.horizon_minutes)
            )
        ).all()
        for row in rows:
            available = row[4] <= source.observation_at
            outcomes.setdefault(row[0], []).append(
                {
                    "horizonMinutes": row[1],
                    "status": row[2] if available else "unavailable_at_query_time",
                    "reason": row[3],
                    "outcomeEndAt": row[4].isoformat(),
                    "outcomeId": str(row[5]) if row[5] and available else None,
                    "result": row[6] if available else None,
                }
            )
    return {
        "similarityVersion": "research_similarity_v1",
        "querySnapshotId": str(record.id),
        "candidateCount": len(candidates),
        "candidateLimit": settings.historical_research_case_candidates,
        "cases": [
            {
                "observationId": str(candidate.id),
                "snapshotId": str(candidate.snapshot_id),
                "symbol": candidate.features_json.get("symbol"),
                "observationAt": candidate.observed_at.isoformat(),
                "patterns": candidate.features_json.get("pattern_type"),
                "features": candidate.features_json,
                "similarity": str(score.score),
                "matchedReasons": score.matched_reasons,
                "differingReasons": score.differing_reasons,
                "quality": candidate.features_json.get("quality"),
                "subsequentOutcomes": outcomes.get(candidate.id, []),
            }
            for score, candidate in ranked
        ],
        "warnings": [
            "Similarity uses historical features only, never subsequent outcomes.",
            "Scores describe feature similarity, not future probabilities or opportunity rankings.",
            "Search is limited to prior observations in this experiment with the same symbol, source, and research configuration.",
        ],
    }
