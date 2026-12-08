from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from app.modules.futures_scanner.schemas import (
    Candidate,
    FuturesBar,
    FuturesMarket,
    RankingPolicy,
    ScanRequest,
)
from app.modules.indicators.atr import calculate_atr
from app.modules.indicators.ema import calculate_ema_series, latest_ema
from app.modules.indicators.rsi import calculate_rsi


def bounded(value: Decimal) -> Decimal:
    return max(Decimal(0), min(Decimal(1), value))


def rounded(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"))


def rank_market(
    market: FuturesMarket,
    context: list[FuturesBar],
    setup: list[FuturesBar],
    policy: RankingPolicy,
    request: ScanRequest,
) -> tuple[Candidate | None, str | None]:
    context_closes = [bar.close for bar in context]
    setup_closes = [bar.close for bar in setup]
    fast_series = calculate_ema_series(context_closes, policy.fast_period)
    fast, earlier_fast = fast_series[-1], fast_series[-1 - policy.slope_bars]
    slow = latest_ema(context_closes, policy.slow_period)
    setup_fast = latest_ema(setup_closes, policy.fast_period)
    context_atr = calculate_atr(context, policy.momentum_period)
    setup_atr = calculate_atr(setup, policy.momentum_period)
    rsi = calculate_rsi(setup_closes, policy.momentum_period)
    if (
        fast is None
        or earlier_fast is None
        or slow is None
        or setup_fast is None
        or context_atr is None
        or setup_atr is None
        or rsi is None
        or context_atr <= 0
        or setup_atr <= 0
    ):
        return None, "Insufficient or flat indicator history"
    direction: Literal["long", "short"]
    if context[-1].close > fast > slow and fast > earlier_fast:
        direction = "long"
        sign = Decimal(1)
    elif context[-1].close < fast < slow and fast < earlier_fast:
        direction = "short"
        sign = Decimal(-1)
    else:
        return None, "Context trend and EMA slope are not aligned"
    directional_rsi = rsi if direction == "long" else 100 - rsi
    if not policy.min_rsi_long <= directional_rsi <= policy.max_rsi_long:
        return None, "Setup momentum is weak or extended"
    extension = sign * (setup[-1].close - setup_fast) / setup_atr
    if not 0 < extension <= policy.max_extension_atr:
        return None, "Setup price is unconfirmed or too extended from its EMA"
    atr_percent = setup_atr / setup[-1].close * 100
    if not policy.min_atr_percent <= atr_percent <= policy.max_atr_percent:
        return None, "Setup volatility is outside the policy range"
    volume_baseline = (
        sum((bar.volume for bar in setup[-policy.volume_period - 1 : -1]), Decimal(0))
        / policy.volume_period
    )
    if volume_baseline <= 0 or setup[-1].volume <= 0:
        return None, "Missing or zero setup volume"
    relative_volume = setup[-1].volume / volume_baseline
    previous = setup[-policy.breakout_period - 1 : -1]
    breakout = (
        setup[-1].close > max(bar.high for bar in previous)
        if direction == "long"
        else setup[-1].close < min(bar.low for bar in previous)
    )
    trend = sign * (fast - slow) / context_atr
    slope = sign * (fast - earlier_fast) / context_atr
    components = {
        "trend": policy.trend_weight * bounded(trend / policy.trend_full_scale_atr),
        "slope": policy.slope_weight * bounded(slope / policy.slope_full_scale_atr),
        "momentum": policy.momentum_weight
        * bounded((directional_rsi - 50) / (policy.max_rsi_long - 50)),
        "volume": policy.volume_weight * bounded(relative_volume / policy.volume_full_scale),
        "breakout": policy.breakout_weight if breakout else Decimal(0),
        "funding_penalty": -policy.funding_penalty_points
        * bounded(max(Decimal(0), sign * market.funding_rate) / request.max_abs_funding_rate),
        "spread_penalty": -policy.spread_penalty_points
        * bounded(market.spread_bps / request.max_spread_bps),
    }
    components = {key: rounded(value) for key, value in components.items()}
    score = max(Decimal(0), min(Decimal(100), sum(components.values(), Decimal(0))))
    if score < request.min_score:
        return None, "Directional score is below the configured minimum"
    reasons = [
        f"{direction.title()} context: close, EMA {policy.fast_period}, EMA {policy.slow_period} and slope align.",
        f"Setup RSI {rounded(rsi)} is within the directional momentum range.",
        f"Finalized setup volume is {rounded(relative_volume)} times its preceding baseline.",
    ]
    reasons.append(
        "Setup closed beyond its prior range."
        if breakout
        else "Setup remains inside its prior range."
    )
    warnings = ["Heuristic ranking score; no calibrated probability or expected return."]
    if sign * market.funding_rate > 0:
        warnings.append("Reported funding rate is a cost for this side if unchanged at settlement.")
    return Candidate(
        symbol=market.symbol,
        base_asset=market.base_asset,
        direction=direction,
        score=score,
        last_closed_price=setup[-1].close,
        mark_price=market.mark_price,
        quote_volume_usdt=market.quote_volume_usdt,
        change_24h_percent=market.change_24h_percent,
        funding_rate=market.funding_rate,
        next_funding_at=market.next_funding_at,
        spread_bps=market.spread_bps,
        market_data_at=market.market_data_at,
        context_closed_at=datetime.fromtimestamp((context[-1].close_time_ms + 1) / 1000, tz=UTC),
        setup_closed_at=datetime.fromtimestamp((setup[-1].close_time_ms + 1) / 1000, tz=UTC),
        metrics={
            "context_ema_fast": fast,
            "context_ema_slow": slow,
            "context_atr": context_atr,
            "context_slope_atr": rounded(slope),
            "context_trend_atr": rounded(trend),
            "setup_ema_fast": setup_fast,
            "setup_rsi": rounded(rsi),
            "setup_atr": setup_atr,
            "setup_atr_percent": rounded(atr_percent),
            "setup_extension_atr": rounded(extension),
            "relative_volume": rounded(relative_volume),
        },
        score_components=components,
        reasons=reasons,
        warnings=warnings,
    ), None
