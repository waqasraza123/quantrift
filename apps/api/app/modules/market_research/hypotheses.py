from decimal import Decimal

from app.modules.advanced_features.pressure import lower_wick_ratio, upper_wick_ratio
from app.modules.candles.models import Candle
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.evidence import evidence, observation_id
from app.modules.market_research.schemas import (
    PatternObservation,
    ResearchEvidence,
    ResearchHypothesis,
)


VOLUME_LIMITATION = (
    "OHLCV volume includes both counterparties. "
    "Candle colour does not identify aggressive trade side."
)


def build_hypotheses(
    candles: list[Candle],
    patterns: list[PatternObservation],
    facts: list[ResearchEvidence],
    config: ResearchConfiguration,
) -> tuple[list[ResearchHypothesis], list[ResearchEvidence]]:
    hypotheses: list[ResearchHypothesis] = []
    extra: list[ResearchEvidence] = []
    seen: set[tuple[str, str]] = set()
    for pattern in patterns:
        if pattern.status != "confirmed" or len(pattern.pivots) != 2:
            continue
        first, second = pattern.pivots
        volume = second.indicators.get("relative_volume")
        wick = (
            lower_wick_ratio(candles[second.index])
            if second.kind == "low"
            else upper_wick_ratio(candles[second.index])
        )
        rejection = wick >= config.rejection_wick_fraction
        classification: str | None = None
        if pattern.kind in {"equal_low_momentum_disagreement", "equal_high_momentum_disagreement"}:
            if volume is not None and volume >= config.volume_expansion:
                classification = (
                    "potential_selling_absorption"
                    if second.kind == "low"
                    else "potential_buying_absorption"
                )
        if pattern.kind in {"regular_bullish_divergence", "regular_bearish_divergence"}:
            if rejection and volume is not None and volume <= config.volume_contraction:
                classification = (
                    "potential_selling_exhaustion"
                    if second.kind == "low"
                    else "potential_buying_exhaustion"
                )
        if classification is None or (classification, second.id) in seen:
            continue
        seen.add((classification, second.id))
        fact = evidence(
            f"{classification}_observations",
            "The pivot price relationship coexists with observed volume and wick measurements.",
            [candles[first.index], candles[second.index]],
            {
                "first_price": first.price,
                "second_price": second.price,
                "relative_volume": volume,
                "wick_fraction": wick,
                "rejection_threshold": config.rejection_wick_fraction,
                "price_tolerance": pattern.tolerance,
            },
            available_at=pattern.first_observable_at,
        )
        opposite = tuple(
            item.id
            for item in facts
            if item.kind == "contradiction"
            and item.available_at <= pattern.first_observable_at
            and any(ref.candle_id == second.candle.candle_id for ref in item.references)
        )
        first_explanation = (
            "Price rejection with contracting activity may be consistent with "
            "possible selling exhaustion."
            if classification == "potential_selling_exhaustion"
            else "Price rejection with contracting activity may be consistent with "
            "possible buying exhaustion."
            if classification == "potential_buying_exhaustion"
            else "Available demand may be absorbing selling activity."
            if second.kind == "low"
            else "Available supply may be absorbing buying activity."
        )
        hypotheses.append(
            ResearchHypothesis(
                id=observation_id(classification, first.id, second.id, config.model_dump_json()),
                classification=classification,
                explanations=(
                    first_explanation,
                    "Repeated pressure may be weakening the observed price floor."
                    if second.kind == "low"
                    else "Repeated pressure may be weakening the observed price ceiling.",
                    "Temporary consolidation or exhaustion may explain the same measurements; "
                    "the market remains unresolved.",
                ),
                supporting_evidence_ids=(*pattern.evidence_ids, fact.id),
                contradictory_evidence_ids=opposite,
            )
        )
        extra.append(fact)
    return hypotheses, extra
