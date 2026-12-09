from decimal import Decimal

from app.modules.indicators.native.cache import Bundle
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import (
    ATRParameters,
    PercentileParameters,
    StatisticsParameters,
    WindowParameters,
    NoParameters,
)
from app.modules.indicators.native.rolling import percentile
from app.modules.indicators.native.trend import bands
from app.modules.indicators.native.parameters import BandsParameters


def atr(context: CalculationContext, parameters: ATRParameters) -> Bundle:
    values = context.atr(parameters.period, parameters.smoothing)
    percentages = tuple(
        100 * value / candle.close if value is not None else None
        for value, candle in zip(values, context.candles, strict=True)
    )
    return Bundle((("value", values), ("percent", percentages)))


def _relative_volume(context: CalculationContext, parameters: WindowParameters) -> Bundle:
    statistics = context.statistics(parameters.period, "volume")
    means, deviations, volumes = (
        statistics.get("mean"),
        statistics.get("deviation"),
        context.source("volume"),
    )
    relative: list[Decimal | None] = []
    z_scores: list[Decimal | None] = []
    for index, value in enumerate(volumes):
        baseline = means[index - 1] if index else None
        spread = deviations[index - 1] if index else None
        relative.append(
            value / baseline
            if value is not None and baseline is not None and baseline > 0
            else None
        )
        z_scores.append(
            (value - baseline) / spread
            if value is not None and baseline is not None and spread is not None and spread > 0
            else None
        )
    return Bundle((("relative", tuple(relative)), ("zscore", tuple(z_scores))))


def relative_volume(context: CalculationContext, parameters: WindowParameters) -> Bundle:
    return context.compute(
        "preceding_volume_statistics",
        (parameters.period,),
        lambda: _relative_volume(context, parameters),
    )


def statistics(context: CalculationContext, parameters: StatisticsParameters) -> Bundle:
    observed = context.source(parameters.source)
    mean = context.ema(parameters.ema_period, parameters.source)
    spans = context.atr(parameters.atr_period)
    z_score = context.statistics(parameters.period, parameters.source).get("zscore")
    percentage = tuple(
        100 * (value - reference) / reference
        if value is not None and reference not in {None, 0}
        else None
        for value, reference in zip(observed, mean, strict=True)
    )
    normalized = tuple(
        (value - reference) / span
        if value is not None and reference is not None and span is not None and span > 0
        else None
        for value, reference, span in zip(observed, mean, spans, strict=True)
    )
    return Bundle(
        (
            ("zscore", z_score),
            ("ema_distance_percent", percentage),
            ("atr_normalized_distance", normalized),
        )
    )


def volatility_percentile(context: CalculationContext, parameters: PercentileParameters) -> Bundle:
    def build() -> Bundle:
        source = (
            context.atr(parameters.period)
            if parameters.metric == "atr"
            else bands(context, BandsParameters(period=parameters.period)).get("bandwidth")
        )
        values = percentile(source, parameters.lookback, parameters.tie_method)
        return Bundle((("value", values), ("measurement", source)))

    return context.compute(
        "historical_percentile",
        tuple(parameters.model_dump(mode="json").values()),
        build,
        parameters.lookback,
    )


def anatomy(context: CalculationContext, parameters: NoParameters) -> Bundle:
    ranges = tuple(candle.high - candle.low for candle in context.candles)
    bodies = tuple(abs(candle.close - candle.open) for candle in context.candles)
    body_percent = tuple(
        100 * body / span if span else Decimal(0) for body, span in zip(bodies, ranges, strict=True)
    )
    upper = tuple(
        100 * (candle.high - max(candle.open, candle.close)) / span if span else Decimal(0)
        for candle, span in zip(context.candles, ranges, strict=True)
    )
    lower = tuple(
        100 * (min(candle.open, candle.close) - candle.low) / span if span else Decimal(0)
        for candle, span in zip(context.candles, ranges, strict=True)
    )
    return Bundle(
        (
            ("range", ranges),
            ("body", bodies),
            ("body_percent", body_percent),
            ("upper_wick_percent", upper),
            ("lower_wick_percent", lower),
        )
    )


def volume(context: CalculationContext, parameters: NoParameters) -> Bundle:
    return Bundle((("value", context.source("volume")),))
