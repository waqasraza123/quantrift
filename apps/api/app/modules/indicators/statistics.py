from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext


@dataclass(frozen=True)
class RollingStatistic:
    mean: Decimal
    standard_deviation: Decimal
    z_score: Decimal | None


def calculate_rolling_statistics(
    values: Sequence[Decimal | None],
    period: int,
) -> list[RollingStatistic | None]:
    with localcontext() as context:
        context.prec = 60
        if period < 2:
            raise ValueError("Statistics period must be at least two")
        result: list[RollingStatistic | None] = []
        window: deque[Decimal] = deque()
        total = Decimal(0)
        squares = Decimal(0)
        for value in values:
            if value is None:
                window.clear()
                total = squares = Decimal(0)
                result.append(None)
                continue
            if not value.is_finite():
                raise ValueError("Statistics inputs must be finite")
            window.append(value)
            total += value
            squares += value * value
            if len(window) > period:
                removed = window.popleft()
                total -= removed
                squares -= removed * removed
            if len(window) < period:
                result.append(None)
                continue
            mean = total / period
            variance = max(Decimal(0), squares / period - mean * mean)
            deviation = variance.sqrt()
            result.append(
                RollingStatistic(mean, deviation, (value - mean) / deviation if deviation else None)
            )
        return result


def percentage_deviation(price: Decimal, mean: Decimal | None) -> Decimal | None:
    return (price - mean) / mean * 100 if mean is not None and mean != 0 else None


@dataclass(frozen=True)
class BollingerPoint:
    middle: Decimal
    upper: Decimal
    lower: Decimal
    bandwidth: Decimal | None
    percent_b: Decimal | None


def calculate_bollinger_series(
    values: list[Decimal],
    period: int = 20,
    multiplier: Decimal = Decimal("2"),
) -> list[BollingerPoint | None]:
    if not multiplier.is_finite() or multiplier <= 0:
        raise ValueError("Bollinger multiplier must be positive")
    result: list[BollingerPoint | None] = []
    for value, statistic in zip(
        values, calculate_rolling_statistics(list(values), period), strict=True
    ):
        if statistic is None:
            result.append(None)
            continue
        upper = statistic.mean + statistic.standard_deviation * multiplier
        lower = statistic.mean - statistic.standard_deviation * multiplier
        result.append(
            BollingerPoint(
                statistic.mean,
                upper,
                lower,
                (upper - lower) / statistic.mean if statistic.mean else None,
                (value - lower) / (upper - lower) if upper != lower else None,
            )
        )
    return result
