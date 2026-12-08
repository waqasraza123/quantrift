from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.indicators.macd import MomentumPoint
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.schemas import MomentumObservation
from app.modules.market_research.series import ResearchSeries


def histogram_condition(previous: Decimal | None, current: Decimal | None) -> str:
    if previous is None or current is None:
        return "UNKNOWN"
    if current > 0:
        return (
            "positive_expansion"
            if current > previous
            else "positive_contraction"
            if current < previous
            else "unchanged"
        )
    if current < 0:
        return (
            "negative_expansion"
            if current < previous
            else "negative_contraction"
            if current > previous
            else "unchanged"
        )
    return "zero_histogram"


def describe_rsi(
    candles: list[Candle],
    series: ResearchSeries,
    config: ResearchConfiguration,
) -> MomentumObservation:
    current = series.rsi[-1]
    previous = series.rsi[-2] if len(series.rsi) > 1 else None
    conditions: list[str] = []
    if current is not None:
        conditions.append(
            "extremely_oversold"
            if current <= config.rsi_extreme_low
            else "oversold"
            if current <= config.rsi_low
            else "extremely_overbought"
            if current >= config.rsi_extreme_high
            else "overbought"
            if current >= config.rsi_high
            else "mid_range"
        )
    if current is not None and previous is not None:
        conditions.append(
            "rising" if current > previous else "falling" if current < previous else "unchanged"
        )
        if previous <= config.rsi_low < current:
            conditions.append("momentum_recovery")
        if previous >= config.rsi_high > current:
            conditions.append("momentum_deterioration")
        if previous <= config.rsi_midpoint < current:
            conditions.append("midpoint_cross_up")
        if previous >= config.rsi_midpoint > current:
            conditions.append("midpoint_cross_down")
    return MomentumObservation(
        period=config.rsi_period,
        timestamp=candles[-1].timestamp,
        values={"value": current, "previous": previous},
        conditions=tuple(conditions) or ("UNKNOWN",),
    )


def describe_oscillator(
    candles: list[Candle],
    points: list[MomentumPoint],
    config: ResearchConfiguration,
) -> MomentumObservation:
    current = points[-1]
    previous = points[-2] if len(points) > 1 else MomentumPoint(None, None, None)
    conditions = [histogram_condition(previous.histogram, current.histogram)]
    if previous.histogram is not None and current.histogram is not None:
        if previous.histogram <= 0 < current.histogram:
            conditions.append("line_cross_signal_up")
        if previous.histogram >= 0 > current.histogram:
            conditions.append("line_cross_signal_down")
    if previous.line is not None and current.line is not None:
        if previous.line <= 0 < current.line:
            conditions.append("line_cross_zero_up")
        if previous.line >= 0 > current.line:
            conditions.append("line_cross_zero_down")
    if (
        len(points) > 2
        and points[-3].histogram is not None
        and previous.histogram is not None
        and current.histogram is not None
    ):
        before = points[-3].histogram
        if before is not None and before > previous.histogram < current.histogram:
            conditions.append("histogram_turn_up")
        if before is not None and before < previous.histogram > current.histogram:
            conditions.append("histogram_turn_down")
    return MomentumObservation(
        parameters={
            "fast": config.macd_fast,
            "slow": config.macd_slow,
            "signal": config.macd_signal,
        },
        timestamp=candles[-1].timestamp,
        values={
            "line": current.line,
            "signal": current.signal,
            "histogram": current.histogram,
            "previous_line": previous.line,
            "previous_signal": previous.signal,
            "previous_histogram": previous.histogram,
        },
        conditions=tuple(conditions),
    )
