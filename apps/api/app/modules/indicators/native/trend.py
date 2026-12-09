from decimal import Decimal

from app.modules.indicators.native.cache import Bundle
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import (
    AverageParameters,
    SimpleAverageParameters,
    BandsParameters,
    TrendMagicParameters,
)


def ema(context: CalculationContext, parameters: AverageParameters) -> Bundle:
    return Bundle(
        (("value", context.ema(parameters.period, parameters.source, parameters.initialization)),)
    )


def sma(context: CalculationContext, parameters: SimpleAverageParameters) -> Bundle:
    return Bundle(
        (("value", context.statistics(parameters.period, parameters.source).get("mean")),)
    )


def bands(context: CalculationContext, parameters: BandsParameters) -> Bundle:
    def build() -> Bundle:
        statistics = context.statistics(parameters.period, parameters.source)
        mean, deviation, source = (
            statistics.get("mean"),
            statistics.get("deviation"),
            context.source(parameters.source),
        )
        upper = tuple(
            value + parameters.multiplier * spread
            if value is not None and spread is not None
            else None
            for value, spread in zip(mean, deviation, strict=True)
        )
        lower = tuple(
            value - parameters.multiplier * spread
            if value is not None and spread is not None
            else None
            for value, spread in zip(mean, deviation, strict=True)
        )
        bandwidth = tuple(
            100 * (high - low) / basis
            if high is not None and low is not None and basis not in {None, 0}
            else None
            for high, low, basis in zip(upper, lower, mean, strict=True)
        )
        percent_b = tuple(
            (value - low) / (high - low)
            if value is not None and high is not None and low is not None and high != low
            else None
            for value, high, low in zip(source, upper, lower, strict=True)
        )
        return Bundle(
            (
                ("basis", mean),
                ("upper", upper),
                ("lower", lower),
                ("bandwidth", bandwidth),
                ("percent_b", percent_b),
            )
        )

    return context.compute(
        "bollinger_bands_population",
        (parameters.period, parameters.multiplier, parameters.source),
        build,
    )


def trend_magic(context: CalculationContext, parameters: TrendMagicParameters) -> Bundle:
    def build() -> Bundle:
        typical = context.source("hlc3")
        mean = context.statistics(parameters.cci_period, "hlc3").get("mean")
        atr = context.atr(parameters.atr_period, parameters.smoothing)
        values: list[Decimal | None] = []
        cci_values: list[Decimal | None] = []
        previous: Decimal | None = None
        for index, candle in enumerate(context.candles):
            basis, span, price = mean[index], atr[index], typical[index]
            if basis is None or span is None or price is None:
                values.append(None)
                cci_values.append(None)
                previous = None
                continue
            history = typical[index + 1 - parameters.cci_period : index + 1]
            absolute_deviation = (
                sum((abs(value - basis) for value in history if value is not None), Decimal(0))
                / parameters.cci_period
            )
            cci = (
                (price - basis) / (Decimal("0.015") * absolute_deviation)
                if absolute_deviation
                else Decimal(0)
            )
            candidate = (
                candle.low - span * parameters.multiplier
                if cci >= 0
                else candle.high + span * parameters.multiplier
            )
            previous = (
                candidate
                if previous is None
                else max(candidate, previous)
                if cci >= 0
                else min(candidate, previous)
            )
            cci_values.append(cci)
            values.append(previous)
        return Bundle((("value", tuple(values)), ("cci", tuple(cci_values))))

    return context.compute(
        "trend_magic_stateful",
        tuple(parameters.model_dump(mode="json").values()),
        build,
        parameters.cci_period,
    )
