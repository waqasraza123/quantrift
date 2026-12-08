from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.market_research.evidence import evidence
from app.modules.market_research.schemas import ResearchEvidence, SwingObservation


def swing_volume_comparison(
    candles: list[Candle],
    swings: tuple[SwingObservation, ...],
) -> ResearchEvidence | None:
    confirmed = [swing for swing in swings if swing.status == "confirmed"]
    if len(confirmed) < 3:
        return None
    first, middle, last = confirmed[-3:]
    initial_leg = candles[first.index + 1 : middle.index + 1]
    later_leg = candles[middle.index + 1 : last.index + 1]
    if not initial_leg or not later_leg:
        return None
    initial_values = [candle.volume for candle in initial_leg]
    later_values = [candle.volume for candle in later_leg]
    initial = (
        sum((value for value in initial_values if value is not None), Decimal(0))
        if all(value is not None for value in initial_values)
        else None
    )
    later = (
        sum((value for value in later_values if value is not None), Decimal(0))
        if all(value is not None for value in later_values)
        else None
    )
    first_mean = initial / len(initial_leg) if initial is not None else None
    second_mean = later / len(later_leg) if later is not None else None
    return evidence(
        "swing_movement_volume",
        "Total and per-candle volume across consecutive confirmed swing movements; "
        "trade side is not inferred.",
        [*initial_leg, *later_leg],
        {
            "initial_leg_volume": initial,
            "later_leg_volume": later,
            "initial_leg_candles": len(initial_leg),
            "later_leg_candles": len(later_leg),
            "initial_leg_mean": first_mean,
            "later_leg_mean": second_mean,
            "per_candle_ratio": second_mean / first_mean
            if first_mean is not None and first_mean > 0 and second_mean is not None
            else None,
        },
        available_at=last.available_at,
    )
