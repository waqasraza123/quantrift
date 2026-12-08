from dataclasses import dataclass
from decimal import Decimal

from app.modules.indicators.ema import calculate_ema_series


@dataclass(frozen=True)
class MomentumPoint:
    line: Decimal | None
    signal: Decimal | None
    histogram: Decimal | None


def signal_series(values: list[Decimal | None], period: int) -> list[MomentumPoint]:
    if period < 1:
        raise ValueError("Signal period must be positive")
    result: list[MomentumPoint] = []
    run: list[Decimal] = []
    signal: Decimal | None = None
    multiplier = Decimal(2) / Decimal(period + 1)
    for value in values:
        if value is None:
            run.clear()
            signal = None
        elif signal is None:
            run.append(value)
            if len(run) == period:
                signal = sum(run, Decimal(0)) / period
                run.clear()
        else:
            signal = (value - signal) * multiplier + signal
        result.append(
            MomentumPoint(
                value, signal, value - signal if value is not None and signal is not None else None
            )
        )
    return result


def calculate_macd_series(
    values: list[Decimal],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> list[MomentumPoint]:
    if not 0 < fast_period < slow_period or signal_period < 1:
        raise ValueError("Invalid MACD periods")
    fast = calculate_ema_series(values, fast_period)
    slow = calculate_ema_series(values, slow_period)
    lines = [
        left - right if left is not None and right is not None else None
        for left, right in zip(fast, slow, strict=True)
    ]
    return signal_series(lines, signal_period)


def calculate_macd(
    values: list[Decimal],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> dict[str, object]:
    series = calculate_macd_series(values, fast_period, slow_period, signal_period)
    latest = series[-1] if series else MomentumPoint(None, None, None)
    return macd_payload(latest.line, latest.signal, latest.histogram)


def latest_non_null(values: list[Decimal | None]) -> Decimal | None:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def macd_payload(
    macd_value: Decimal | None,
    signal_value: Decimal | None,
    histogram: Decimal | None,
) -> dict[str, object]:
    return {
        "macd": macd_value,
        "signal": signal_value,
        "histogram": histogram,
        "state": macd_state(macd_value, signal_value, histogram),
        "isReady": macd_value is not None and signal_value is not None,
    }


def macd_state(
    macd_value: Decimal | None,
    signal_value: Decimal | None,
    histogram: Decimal | None,
) -> str:
    if macd_value is None or signal_value is None or histogram is None:
        return "unknown"
    if macd_value > signal_value and histogram > 0:
        return "bullish"
    if macd_value < signal_value and histogram < 0:
        return "bearish"
    return "neutral"
