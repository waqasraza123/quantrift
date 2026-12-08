from decimal import Decimal

from app.modules.advanced_features.swing_structure import is_swing_high, is_swing_low
from app.modules.candles.models import Candle
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.evidence import candle_reference, observation_id
from app.modules.market_research.schemas import StructureObservation, SwingObservation
from app.modules.market_research.series import ResearchSeries


def price_tolerance(price: Decimal, atr: Decimal | None, config: ResearchConfiguration) -> Decimal:
    return max(
        abs(price) * config.price_fraction_tolerance,
        (atr or Decimal(0)) * config.price_atr_tolerance,
    )


def price_relation(previous: Decimal, current: Decimal, tolerance: Decimal, side: str) -> str:
    if abs(current - previous) <= tolerance:
        return "equal_high" if side == "high" else "equal_low"
    if current > previous:
        return "higher_high" if side == "high" else "higher_low"
    return "lower_high" if side == "high" else "lower_low"


def structure_label(swings: list[SwingObservation]) -> str:
    highs = [swing for swing in swings if swing.kind == "high" and swing.status == "confirmed"]
    lows = [swing for swing in swings if swing.kind == "low" and swing.status == "confirmed"]
    if len(highs) < 2 or len(lows) < 2:
        return "UNKNOWN"
    pair = (highs[-1].relation, lows[-1].relation)
    if pair == ("higher_high", "higher_low"):
        return "UPTREND"
    if pair == ("lower_high", "lower_low"):
        return "DOWNTREND"
    if pair == ("equal_high", "equal_low"):
        return "RANGE"
    return "TRANSITIONAL"


def detect_structure(
    candles: list[Candle],
    series: ResearchSeries,
    config: ResearchConfiguration,
) -> StructureObservation:
    swings: list[SwingObservation] = []
    previous: dict[str, SwingObservation] = {}
    labels: list[str] = []
    for index in range(config.swing_left, len(candles)):
        available_right = min(config.swing_right, len(candles) - index - 1)
        for side in ("high", "low"):
            confirmed = available_right == config.swing_right
            predicate = is_swing_high if side == "high" else is_swing_low
            if not predicate(candles, index, config.swing_left, 0):
                continue
            invalidating = next(
                (
                    candle_reference(candles[offset])
                    for offset in range(index + 1, index + available_right + 1)
                    if (
                        candles[offset].high >= candles[index].high
                        if side == "high"
                        else candles[offset].low <= candles[index].low
                    )
                ),
                None,
            )
            if invalidating is not None:
                confirmed = False
            price = candles[index].high if side == "high" else candles[index].low
            tolerance = price_tolerance(price, series.atr[index], config)
            predecessor = previous.get(side)
            confirmation = (
                candle_reference(candles[index + config.swing_right]) if confirmed else None
            )
            pivot = SwingObservation(
                id=observation_id(
                    str(candles[index].workspace_id),
                    str(candles[index].symbol_id),
                    str(candles[index].source_id),
                    candles[index].timeframe,
                    candles[index].timestamp.isoformat(),
                    side,
                ),
                kind="high" if side == "high" else "low",
                index=index,
                price=price,
                occurred_at=candles[index].timestamp,
                confirmed_at=confirmation.available_at if confirmation else None,
                available_at=confirmation.available_at
                if confirmation
                else candle_reference(candles[index]).available_at,
                status="invalidated"
                if invalidating
                else "confirmed"
                if confirmed
                else "provisional",
                invalidated_at=invalidating.available_at if invalidating else None,
                candle=candle_reference(candles[index]),
                confirmation_candle=confirmation,
                tolerance=tolerance,
                relation=price_relation(
                    predecessor.price, price, max(tolerance, predecessor.tolerance), side
                )
                if predecessor
                and predecessor.available_at
                <= (
                    confirmation.available_at
                    if confirmation
                    else candle_reference(candles[index]).available_at
                )
                else "UNKNOWN",
                indicators=series.pivot_values(index),
            )
            swings.append(pivot)
            if confirmed:
                previous[side] = pivot
                label = structure_label(swings)
                if label != "UNKNOWN" and (not labels or label != labels[-1]):
                    labels.append(label)
    confirmed_swings = [swing for swing in swings if swing.status == "confirmed"]
    highs = [swing.price for swing in confirmed_swings if swing.kind == "high"][-2:]
    lows = [swing.price for swing in confirmed_swings if swing.kind == "low"][-2:]
    return StructureObservation(
        label=structure_label(swings),
        swings=tuple(swings),
        range_high=max(highs) if highs else None,
        range_low=min(lows) if lows else None,
        transition=f"{labels[-2]} -> {labels[-1]}" if len(labels) > 1 else None,
    )
