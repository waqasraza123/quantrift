from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.evidence import candle_reference
from app.modules.market_research.schemas import SwingObservation


def pattern_lifecycle(
    candles: list[Candle],
    second: SwingObservation,
    level: Decimal,
    tolerance: Decimal,
    config: ResearchConfiguration,
) -> tuple[
    Literal["provisional", "confirmed", "invalidated", "expired"], datetime | None, datetime
]:
    available_at = (
        (second.confirmed_at or second.available_at)
        if config.require_confirmed_swings
        else second.candle.available_at
    )
    expires = (
        available_at
        + timeframe_duration(Timeframe(candles[-1].timeframe)) * config.pattern_expiry_bars
    )
    invalidation = second.invalidated_at
    if invalidation is not None and invalidation > expires:
        invalidation = None
    for candle in candles[second.index + 1 :]:
        closed = candle_reference(candle).available_at
        if closed <= available_at or closed > expires:
            continue
        broken = (
            candle.close < level - tolerance
            if second.kind == "low"
            else candle.close > level + tolerance
        )
        if broken:
            invalidation = min(invalidation, closed) if invalidation else closed
            break
    if invalidation is not None:
        return "invalidated", invalidation, expires
    if candle_reference(candles[-1]).available_at >= expires:
        return "expired", None, expires
    return ("confirmed" if second.status == "confirmed" else "provisional"), None, expires
