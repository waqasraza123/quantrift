from collections import deque
from collections.abc import Sequence
from decimal import Decimal, localcontext

from app.modules.indicators.native.cache import Series


def average(values: Sequence[Decimal | None], period: int) -> Series:
    window: deque[Decimal] = deque()
    total = Decimal(0)
    result: list[Decimal | None] = []
    for value in values:
        if value is None:
            window.clear()
            total = Decimal(0)
        else:
            window.append(value)
            total += value
            if len(window) > period:
                total -= window.popleft()
        result.append(total / period if len(window) == period else None)
    return tuple(result)


def recursive_average(
    values: Sequence[Decimal | None],
    period: int,
    method: str,
    initialization: str = "sma_seed",
) -> Series:
    result: list[Decimal | None] = []
    seed: list[Decimal] = []
    previous: Decimal | None = None
    alpha = Decimal(1) / period if method == "rma" else Decimal(2) / (period + 1)
    for value in values:
        if value is None:
            seed.clear()
            previous = None
        elif previous is None:
            if method == "ema" and initialization == "first_value":
                previous = value
            else:
                seed.append(value)
                if len(seed) == period:
                    previous = sum(seed, Decimal(0)) / period
                    seed.clear()
        else:
            previous += alpha * (value - previous)
        result.append(previous)
    return tuple(result)


def extrema(values: Sequence[Decimal | None], period: int, maximum: bool) -> Series:
    candidates: deque[tuple[int, Decimal]] = deque()
    result: list[Decimal | None] = []
    valid_run = 0
    for index, value in enumerate(values):
        if value is None:
            candidates.clear()
            valid_run = 0
        else:
            valid_run += 1
            while candidates and (
                (candidates[-1][1] <= value) if maximum else (candidates[-1][1] >= value)
            ):
                candidates.pop()
            candidates.append((index, value))
            while candidates and candidates[0][0] <= index - period:
                candidates.popleft()
        result.append(candidates[0][1] if valid_run >= period else None)
    return tuple(result)


def regression_endpoint(values: Sequence[Decimal | None], period: int) -> Series:
    result: list[Decimal | None] = []
    window: deque[Decimal] = deque()
    total = weighted = Decimal(0)
    x_total = Decimal(period * (period - 1)) / 2
    xx_total = Decimal(period * (period - 1) * (2 * period - 1)) / 6
    denominator = period * xx_total - x_total * x_total
    for value in values:
        if value is None:
            window.clear()
            total = weighted = Decimal(0)
        else:
            if len(window) == period:
                oldest = window.popleft()
                weighted -= total - oldest
                total -= oldest
            weighted += len(window) * value
            total += value
            window.append(value)
        if len(window) == period:
            slope = (period * weighted - x_total * total) / denominator
            result.append((total - slope * x_total) / period + slope * (period - 1))
        else:
            result.append(None)
    return tuple(result)


def percentile(values: Sequence[Decimal | None], lookback: int, ties: str) -> Series:
    result: list[Decimal | None] = []
    history: deque[Decimal] = deque()
    for value in values:
        if value is None:
            history.clear()
            result.append(None)
            continue
        if len(history) == lookback:
            below = sum(previous < value for previous in history)
            equal = sum(previous == value for previous in history)
            tie_weight = Decimal(equal) if ties == "weak" else Decimal(equal) / 2
            result.append(100 * (below + tie_weight) / lookback)
        else:
            result.append(None)
        history.append(value)
        if len(history) > lookback:
            history.popleft()
    return tuple(result)


def decimal_string(value: Decimal) -> str:
    with localcontext() as context:
        context.prec = 60
        return format(value.normalize(), "f") if value else "0"
