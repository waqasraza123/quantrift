from decimal import Decimal

from app.modules.indicators.native.cache import Bundle, Series
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import (
    DMIParameters,
    MomentumParameters,
    RSIParameters,
)


def momentum(
    context: CalculationContext, parameters: MomentumParameters, percentage: bool = False
) -> Bundle:
    def build() -> Bundle:
        fast = context.ema(parameters.fast, parameters.source, parameters.initialization)
        slow = context.ema(parameters.slow, parameters.source, parameters.initialization)
        line: Series = tuple(
            None
            if left is None or right is None
            else (left - right) / right * 100
            if percentage and right != 0
            else left - right
            if not percentage
            else None
            for left, right in zip(fast, slow, strict=True)
        )
        signal = context.smooth(
            line,
            (
                "momentum",
                percentage,
                parameters.fast,
                parameters.slow,
                parameters.source,
                parameters.initialization,
            ),
            parameters.signal,
            "ema",
            parameters.initialization,
        )
        histogram = tuple(
            left - right if left is not None and right is not None else None
            for left, right in zip(line, signal, strict=True)
        )
        return Bundle((("line", line), ("signal", signal), ("histogram", histogram)))

    return context.compute(
        "ppo" if percentage else "macd", tuple(parameters.model_dump(mode="json").values()), build
    )


def rsi(context: CalculationContext, parameters: RSIParameters) -> Bundle:
    def build() -> Bundle:
        source = context.source(parameters.source)
        changes: Series = tuple(
            None
            if index == 0 or value is None or source[index - 1] is None
            else value - source[index - 1]
            for index, value in enumerate(source)
        )
        gains = tuple(max(value, Decimal(0)) if value is not None else None for value in changes)
        losses = tuple(max(-value, Decimal(0)) if value is not None else None for value in changes)
        gain = context.smooth(gains, ("rsi_gain", parameters.source), parameters.period, "rma")
        loss = context.smooth(losses, ("rsi_loss", parameters.source), parameters.period, "rma")
        result = tuple(
            None
            if left is None or right is None
            else Decimal(50)
            if left == right == 0
            else Decimal(100)
            if right == 0
            else 100 - 100 / (1 + left / right)
            for left, right in zip(gain, loss, strict=True)
        )
        return Bundle((("value", result),))

    return context.compute("rsi_rma", (parameters.period, parameters.source), build)


def dmi(context: CalculationContext, parameters: DMIParameters) -> Bundle:
    def build() -> Bundle:
        positive: list[Decimal | None] = [None] if context.candles else []
        negative: list[Decimal | None] = [None] if context.candles else []
        for previous, current in zip(context.candles, context.candles[1:], strict=False):
            upward, downward = current.high - previous.high, previous.low - current.low
            positive.append(upward if upward > downward and upward > 0 else Decimal(0))
            negative.append(downward if downward > upward and downward > 0 else Decimal(0))
        tr = context.atr(parameters.di_period, "rma")
        plus = context.smooth(tuple(positive), ("positive_dm",), parameters.di_period, "rma")
        minus = context.smooth(tuple(negative), ("negative_dm",), parameters.di_period, "rma")
        plus_di = tuple(
            None if value is None or span is None else 100 * value / span if span else Decimal(0)
            for value, span in zip(plus, tr, strict=True)
        )
        minus_di = tuple(
            None if value is None or span is None else 100 * value / span if span else Decimal(0)
            for value, span in zip(minus, tr, strict=True)
        )
        dx = tuple(
            None
            if left is None or right is None
            else 100 * abs(left - right) / (left + right)
            if left + right
            else Decimal(0)
            for left, right in zip(plus_di, minus_di, strict=True)
        )
        adx = context.smooth(dx, ("dmi_dx", parameters.di_period), parameters.adx_period, "rma")
        change = tuple(
            None
            if index == 0 or value is None or adx[index - 1] is None
            else value - adx[index - 1]
            for index, value in enumerate(adx)
        )
        return Bundle(
            (
                ("positive_di", plus_di),
                ("negative_di", minus_di),
                ("adx", adx),
                ("adx_change", change),
            )
        )

    return context.compute("dmi_adx_rma", (parameters.di_period, parameters.adx_period), build)


def ppo(context: CalculationContext, parameters: MomentumParameters) -> Bundle:
    return momentum(context, parameters, True)
