from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.chart_screenshots.schemas import ChartScreenshotCandle
from app.modules.chart_setups.schemas import PaperSetup
from app.modules.indicators.atr import calculate_atr
from app.modules.indicators.ema import latest_ema
from app.modules.indicators.rsi import calculate_rsi

MINIMUM_CANDLES = 51
MINIMUM_REWARD_RISK = Decimal("2")
ENTRY_BUFFER_ATR = Decimal("0.1")
ENTRY_ZONE_ATR = Decimal("0.15")
STOP_BUFFER_ATR = Decimal("0.25")
MAXIMUM_RISK_ATR = Decimal("6")


def build_paper_setup(extracted: list[ChartScreenshotCandle]) -> PaperSetup:
    candles = extracted[:-1]
    if len(candles) < MINIMUM_CANDLES:
        return PaperSetup(summary="Zoom out to show at least 52 candles, then try again.")
    closes = [row.close for row in candles]
    fast = latest_ema(closes, 9)
    medium = latest_ema(closes, 21)
    slow = latest_ema(closes, 50)
    rsi = calculate_rsi(closes)
    atr = calculate_atr(
        [Candle(open=row.open, high=row.high, low=row.low, close=row.close) for row in candles]
    )
    if fast is None or medium is None or slow is None or rsi is None or atr is None or atr <= 0:
        return PaperSetup(summary="There is not enough usable price movement for a setup.")
    latest = candles[-1]
    previous = candles[-21:-1]
    bullish = fast > medium > slow and latest.close > fast and Decimal("45") <= rsi <= 70
    bearish = fast < medium < slow and latest.close < fast and Decimal("30") <= rsi <= 55
    if not bullish and not bearish:
        return PaperSetup(
            summary="Wait. Trend and momentum do not agree on a qualifying setup.",
            evidence=[
                f"EMA 9: {fast:.10g}; EMA 21: {medium:.10g}; EMA 50: {slow:.10g}.",
                f"RSI 14: {rsi:.1f}.",
            ],
        )
    breakout = (
        latest.close > max(row.high for row in previous)
        if bullish
        else latest.close < min(row.low for row in previous)
    )
    pullback = (
        latest.low <= fast + atr / 2 and latest.close > candles[-2].close
        if bullish
        else latest.high >= fast - atr / 2 and latest.close < candles[-2].close
    )
    if not breakout and not pullback:
        return PaperSetup(summary="Wait for a confirmed breakout or a pullback into the trend.")
    sign = Decimal("1") if bullish else Decimal("-1")
    trigger = (latest.high if bullish else latest.low) + sign * atr * ENTRY_BUFFER_ATR
    far_entry = trigger + sign * atr * ENTRY_ZONE_ATR
    entry_lower, entry_upper = sorted([trigger, far_entry])
    stop = (
        min(row.low for row in candles[-5:]) - atr * STOP_BUFFER_ATR
        if bullish
        else max(row.high for row in candles[-5:]) + atr * STOP_BUFFER_ATR
    )
    risk = (far_entry - stop) * sign
    if risk <= 0 or risk > atr * MAXIMUM_RISK_ATR or min(stop, entry_lower) <= 0:
        return PaperSetup(
            summary="Wait. The structural stop is too wide or the price levels are invalid."
        )
    targets = [
        far_entry + sign * risk * multiple for multiple in (MINIMUM_REWARD_RISK, Decimal("3"))
    ]
    obstacles = [
        row.high if bullish else row.low
        for row in candles[-50:-1]
        if ((row.high if bullish else row.low) - far_entry) * sign > 0
    ]
    if min(targets) <= 0 or (
        obstacles
        and min((level - far_entry) * sign for level in obstacles) < risk * MINIMUM_REWARD_RISK
    ):
        return PaperSetup(
            summary="Wait. Nearby price structure leaves less than 2:1 reward-to-risk."
        )
    return PaperSetup(
        decision="BUY" if bullish else "SELL",
        summary=(
            f"Conditional {'long' if bullish else 'short'} "
            f"{'breakout' if breakout else 'pullback'} setup."
        ),
        entry_lower=entry_lower,
        entry_upper=entry_upper,
        stop_loss=stop,
        targets=targets,
        reward_risk=MINIMUM_REWARD_RISK,
        entry_condition=(
            "Only consider the entry zone after a new completed candle confirms "
            f"{'above' if bullish else 'below'} {trigger:.10g}; reassess if price skips the zone."
        ),
        invalidation=(
            f"Cancel if price reaches the structural stop at {stop:.10g} before confirmation."
        ),
        evidence=[
            f"EMA 9/21/50 align {'upward' if bullish else 'downward'}.",
            f"RSI 14 is {rsi:.1f}; ATR 14 is {atr:.10g}.",
            "Stop uses the last five candle extremes plus a quarter-ATR buffer.",
            "Projected targets are 2R and 3R from the least favorable entry in the zone.",
        ],
    )
