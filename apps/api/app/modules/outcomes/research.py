from decimal import Decimal, localcontext

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.quality import invalid_candle_ids
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.timeframe_aggregation.aggregator import ceil_to_boundary

RESEARCH_OUTCOME_VERSION = "research_outcome_v1"


def evaluate_research_outcomes(
    snapshot: ResearchSnapshot, future: list[Candle]
) -> dict[str, object]:
    if not future or snapshot.lower.reference_close is None or snapshot.lower.reference_close <= 0:
        raise ValueError("Research outcomes require a reference close and future candles")
    if any(
        not candle.is_final
        or candle.workspace_id != snapshot.workspace_id
        or candle.source_id != snapshot.source_id
        or candle.symbol_id != snapshot.symbol_id
        or candle.timeframe != snapshot.lower_timeframe
        or candle.timestamp < snapshot.observation_at
        for candle in future
    ):
        raise ValueError("Outcome candles do not belong to the snapshot's finalized future scope")
    timeframe = Timeframe(snapshot.lower_timeframe)
    duration = timeframe_duration(timeframe)
    if future[0].timestamp != ceil_to_boundary(snapshot.observation_at, duration):
        raise ValueError("Outcome candles must begin at the first eligible future interval")
    if invalid_candle_ids(future, timeframe) or any(
        later.timestamp - first.timestamp != duration
        for first, later in zip(future, future[1:], strict=False)
    ):
        raise ValueError("Outcome candles must be valid, ordered, and contiguous")
    reference = snapshot.lower.reference_close
    atr = snapshot.lower.atr
    results: list[dict[str, object]] = []
    for pattern in snapshot.lower.patterns:
        if pattern.status not in {"confirmed", "provisional"}:
            continue
        if pattern.side == "low":
            broken = any(candle.close < pattern.level - pattern.tolerance for candle in future)
            recovered = atr is not None and future[-1].close > reference + atr
            label = (
                "new_lower_close"
                if broken
                else "price_recovered"
                if recovered
                else "low_maintained"
                if min(candle.low for candle in future) >= pattern.level - pattern.tolerance
                else "unresolved"
            )
        else:
            broken = any(candle.close > pattern.level + pattern.tolerance for candle in future)
            recovered = atr is not None and future[-1].close < reference - atr
            label = (
                "new_higher_close"
                if broken
                else "price_retreated"
                if recovered
                else "high_maintained"
                if max(candle.high for candle in future) <= pattern.level + pattern.tolerance
                else "unresolved"
            )
        results.append(
            {
                "patternId": pattern.id,
                "statusAtObservation": pattern.status,
                "label": label,
                "level": str(pattern.level),
                "tolerance": str(pattern.tolerance),
            }
        )
    with localcontext() as context:
        context.prec = 60
        close_change_pct = (future[-1].close - reference) / reference * Decimal(100)
    return {
        "version": RESEARCH_OUTCOME_VERSION,
        "futureCandleIds": [str(candle.id) for candle in future],
        "firstFutureCandle": future[0].timestamp.isoformat(),
        "lastFutureCandle": future[-1].timestamp.isoformat(),
        "referenceClose": str(reference),
        "finalClose": str(future[-1].close),
        "highestHigh": str(max(candle.high for candle in future)),
        "lowestLow": str(min(candle.low for candle in future)),
        "closeChangePct": str(close_change_pct),
        "observations": results,
        "excludedPatternIds": [
            pattern.id
            for pattern in snapshot.lower.patterns
            if pattern.status in {"invalidated", "expired"}
        ],
        "probability": None,
        "interpretation": "Descriptive subsequent observations; original snapshot is unchanged.",
    }
