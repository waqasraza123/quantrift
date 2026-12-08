from decimal import Decimal

from app.modules.indicators.ema import calculate_ema_series
from app.modules.indicators.macd import MomentumPoint, signal_series


def calculate_ppo_series(
    values: list[Decimal],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> list[MomentumPoint]:
    if not 0 < fast_period < slow_period or signal_period < 1:
        raise ValueError("Invalid PPO periods")
    fast = calculate_ema_series(values, fast_period)
    slow = calculate_ema_series(values, slow_period)
    lines = [
        (left - right) / right * 100
        if left is not None and right is not None and right != 0
        else None
        for left, right in zip(fast, slow, strict=True)
    ]
    return signal_series(lines, signal_period)
