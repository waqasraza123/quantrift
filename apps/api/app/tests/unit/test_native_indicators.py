from decimal import Decimal
from threading import Event

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.indicator_studio.range_position import calculate as range_position
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicators.native.cache import CalculationCache
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.measurements import (
    anatomy,
    relative_volume,
    statistics,
    volatility_percentile,
)
from app.modules.indicators.native.oscillators import dmi, momentum, rsi
from app.modules.indicators.native.parameters import (
    AverageParameters,
    NoParameters,
    BandsParameters,
    DMIParameters,
    MomentumParameters,
    PercentileParameters,
    RSIParameters,
    SqueezeParameters,
    StatisticsParameters,
    TrendMagicParameters,
    WindowParameters,
)
from app.modules.indicators.native.rolling import (
    average,
    percentile,
    recursive_average,
    regression_endpoint,
)
from app.modules.indicators.native.squeeze import squeeze
from app.modules.indicators.native.trend import bands, ema, trend_magic
from app.tests.unit.test_market_research import candle_fixture


def context(
    values: list[int], cache: CalculationCache | None = None, identity: str = "fixture"
) -> CalculationContext:
    return CalculationContext(
        candle_fixture(values), identity, cache or CalculationCache(128, 8_000_000, 120), 20_000_000
    )


def test_ema_initialization_and_missing_value_reset() -> None:
    values = tuple(map(Decimal, (1, 2, 3, 4)))
    assert recursive_average(values, 3, "ema") == (None, None, Decimal(2), Decimal(3))
    assert recursive_average(values, 3, "ema", "first_value") == (
        Decimal(1),
        Decimal("1.5"),
        Decimal("2.25"),
        Decimal("3.125"),
    )
    assert average((Decimal(1), None, Decimal(3), Decimal(5)), 2) == (None, None, None, Decimal(4))
    assert recursive_average((Decimal(1), Decimal(2), None, Decimal(5)), 2, "rma") == (
        None,
        Decimal("1.5"),
        None,
        None,
    )
    assert ema(context([10]), AverageParameters(period=3, initialization="sma_seed")).get() == (
        None,
    )


def test_population_bands_and_zero_variance() -> None:
    result = bands(context([1, 2, 3]), BandsParameters(period=3))
    assert result.get("basis")[-1] == 2
    assert float(result.get("upper")[-1]) == pytest.approx(2 + 2 * (2 / 3) ** 0.5)
    assert result.get("percent_b")[-1] is not None
    flat = bands(context([10] * 5), BandsParameters(period=3))
    assert flat.get("upper")[-1] == flat.get("lower")[-1] == 10
    assert flat.get("percent_b")[-1] is None
    assert flat.get("bandwidth")[-1] == 0


def test_trend_magic_initializes_from_candidate_and_preserves_state() -> None:
    ctx = context([100, 102, 104, 101, 98, 99, 105, 106])
    parameters = TrendMagicParameters(cci_period=2, atr_period=2)
    result = trend_magic(ctx, parameters)
    spans = ctx.atr(2, "sma")
    previous = None
    for candle, span, cci, value in zip(
        ctx.candles, spans, result.get("cci"), result.get(), strict=True
    ):
        if span is None or cci is None:
            assert value is None
            previous = None
            continue
        candidate = (
            candle.low - span * parameters.multiplier
            if cci >= 0
            else candle.high + span * parameters.multiplier
        )
        assert value == (
            candidate
            if previous is None
            else max(previous, candidate)
            if cci >= 0
            else min(previous, candidate)
        )
        previous = value
    assert result.get()[1] is not None and result.get()[1] > 90
    assert (
        trend_magic(
            context([100] * 4), TrendMagicParameters(cci_period=2, atr_period=2, smoothing="rma")
        ).get()[1]
        == 96
    )


def test_macd_ppo_use_explicit_ema_initialization_and_zero_denominator() -> None:
    ctx = context([10, 11, 14, 12, 16, 17])
    parameters = MomentumParameters(fast=2, slow=3, signal=2, initialization="sma_seed")
    macd, ppo = momentum(ctx, parameters), momentum(ctx, parameters, True)
    for fast, slow, line, percent in zip(
        ctx.ema(2, initialization="sma_seed"),
        ctx.ema(3, initialization="sma_seed"),
        macd.get("line"),
        ppo.get("line"),
        strict=True,
    ):
        if fast is not None and slow is not None:
            assert line == fast - slow
            assert percent == (fast - slow) / slow * 100
    assert macd.get("histogram")[2] is None
    assert macd.get("histogram")[3] == macd.get("line")[3] - macd.get("signal")[3]
    zero = context([10] * 6)
    for candle in zero.candles:
        candle.close = Decimal(0)
    assert all(value is None for value in momentum(zero, parameters, True).get("line"))


def test_wilder_rsi_atr_dmi_and_flat_series() -> None:
    ctx = context([100] * 40)
    assert rsi(ctx, RSIParameters()).get()[13] is None
    assert rsi(ctx, RSIParameters()).get()[14] == 50
    assert ctx.atr(14)[12] is None and ctx.atr(14)[13] == 2
    directional = dmi(ctx, DMIParameters())
    assert directional.get("adx")[26] is None
    assert directional.get("adx")[27] == 0
    assert directional.get("positive_di")[-1] == directional.get("negative_di")[-1] == 0
    rising = context(list(range(100, 150)))
    assert rsi(rising, RSIParameters()).get()[-1] == 100
    assert dmi(rising, DMIParameters()).get("adx")[-1] == 100


@pytest.mark.parametrize("spread,expected", [("6", 3), ("4", 2), ("3", 1), ("1", 0)])
def test_squeeze_levels_require_both_bands_inside_the_same_channel(
    spread: str, expected: int
) -> None:
    ctx = context(list(range(100, 160)))
    for candle in ctx.candles:
        candle.high, candle.low = candle.close + Decimal(spread), candle.close - Decimal(spread)
    result = squeeze(ctx, SqueezeParameters(period=20))
    assert result.get("compression")[-1] == expected
    assert set(value for value in result.get("compression") if value is not None).issubset(
        {Decimal(0), Decimal(1), Decimal(2), Decimal(3)}
    )
    assert result.get("duration")[-1] == (41 if expected else 0)


def test_squeeze_release_is_separate_from_momentum_and_regression_is_endpoint() -> None:
    values = tuple(map(Decimal, (10, 12, 14, 16)))
    assert regression_endpoint(values, 3) == (None, None, Decimal(14), Decimal(16))
    ctx = context([100] * 25 + [120])
    result = squeeze(ctx, SqueezeParameters(period=3))
    assert result.get("compression")[-2] == 3
    assert result.get("release")[-1] == 1
    assert result.get("momentum")[-1] > 0
    assert result.get("momentum")[-1] is not None


def test_relative_volume_excludes_current_and_missing_inputs_remain_missing() -> None:
    ctx = context([100] * 6)
    for candle, volume in zip(ctx.candles, (10, 20, 30, 60, 0, 0), strict=True):
        candle.volume = Decimal(volume)
    measured = relative_volume(ctx, WindowParameters(period=3))
    assert measured.get("relative")[2] is None
    assert measured.get("relative")[3] == 3
    assert float(measured.get("zscore")[3]) == pytest.approx(40 / (200 / 3) ** 0.5)
    missing = context([100] * 8)
    missing.candles[4].volume = None
    assert relative_volume(missing, WindowParameters(period=3)).get("relative")[5] is None


def test_statistics_percentile_membership_and_candle_anatomy() -> None:
    ranks = percentile((Decimal(1), Decimal(2), Decimal(2), Decimal(2), Decimal(9)), 3, "midrank")
    assert ranks[3:] == (Decimal(200) / 3, Decimal(100))
    assert percentile((Decimal(1),) * 4, 3, "weak")[-1] == 100
    assert percentile((Decimal(1),) * 4, 3, "midrank")[-1] == 50
    ctx = context([100] * 130)
    assert statistics(ctx, StatisticsParameters()).get("zscore")[-1] is None
    assert volatility_percentile(ctx, PercentileParameters()).get()[-1] == 50
    candle = ctx.candles[-1]
    candle.open = candle.high = candle.low = candle.close
    fresh = CalculationContext(ctx.candles[-1:], "zero-range", ctx.cache, 10000)
    result = anatomy(fresh, NoParameters())
    assert (
        result.get("body_percent")
        == result.get("upper_wick_percent")
        == result.get("lower_wick_percent")
        == (Decimal(0),)
    )


def test_shared_dependencies_cache_scope_invalidation_and_admission() -> None:
    cache = CalculationCache(128, 8_000_000, 120)
    ctx = context(list(range(100, 160)), cache)
    momentum(ctx, MomentumParameters())
    before = ctx.calculations
    momentum(ctx, MomentumParameters(), True)
    assert ctx.hits >= 2
    assert ctx.calculations - before < before
    repeated = context(list(range(100, 160)), cache)
    momentum(repeated, MomentumParameters())
    assert repeated.calculations == 0
    foreign = context(list(range(100, 160)), cache, "other-workspace-or-revision")
    momentum(foreign, MomentumParameters())
    assert foreign.calculations > 0
    with pytest.raises(AppError):
        CalculationContext(ctx.candles, "limited", cache, 1).ema(20)


def test_registry_extension_and_validated_parameters() -> None:
    assert REGISTRY.get("range_position").definition.explanations
    assert range_position(context([100, 110, 105]), WindowParameters(period=3)).get()[-1] == 50
    with pytest.raises(AppError):
        REGISTRY.get("ema").validate({"period": 100000})
    with pytest.raises(AppError):
        REGISTRY.get("ema").validate({"code": "arbitrary source"})
    with pytest.raises(ValidationError):
        MomentumParameters(fast=30, slow=10)


def test_cooperative_cancellation_withholds_cached_or_new_dependencies() -> None:
    cache = CalculationCache(128, 8_000_000, 120)
    initial = context([100] * 100, cache)
    initial.ema(20)
    stopped = Event()
    stopped.set()
    cancelled = CalculationContext(initial.candles, initial.identity, cache, 20_000_000, stopped)
    with pytest.raises(AppError) as failure:
        cancelled.ema(20)
    assert failure.value.code == "native_calculation_cancelled"
