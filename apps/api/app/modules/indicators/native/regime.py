from decimal import Decimal

from app.modules.indicators.native.cache import Bundle
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.oscillators import dmi
from app.modules.indicators.native.parameters import DMIParameters, RegimeParameters


def regime(context: CalculationContext, parameters: RegimeParameters) -> Bundle:
    def build() -> Bundle:
        fast = context.ema(parameters.fast)
        middle = context.ema(parameters.middle)
        slow = context.ema(parameters.slow)
        movement = dmi(
            context, DMIParameters(di_period=parameters.di_period, adx_period=parameters.adx_period)
        )
        positive, negative, adx = (
            movement.get("positive_di"),
            movement.get("negative_di"),
            movement.get("adx"),
        )
        slope = tuple(
            None
            if index < parameters.slope_bars
            or value is None
            or middle[index - parameters.slope_bars] is None
            else value - middle[index - parameters.slope_bars]
            for index, value in enumerate(middle)
        )
        labels: list[Decimal | None] = []
        for index, strength in enumerate(adx):
            shortest, center, longest, delta, plus, minus = (
                fast[index],
                middle[index],
                slow[index],
                slope[index],
                positive[index],
                negative[index],
            )
            if (
                index + 1 < parameters.slow + parameters.slope_bars
                or shortest is None
                or center is None
                or longest is None
                or delta is None
                or plus is None
                or minus is None
                or strength is None
            ):
                labels.append(None)
            elif strength < parameters.adx_threshold:
                labels.append(Decimal(0))
            elif shortest > center > longest and delta > 0 and plus > minus:
                labels.append(Decimal(1))
            elif shortest < center < longest and delta < 0 and minus > plus:
                labels.append(Decimal(-1))
            else:
                labels.append(Decimal(2))
        return Bundle(
            (
                ("classification", tuple(labels)),
                ("fast", fast),
                ("middle", middle),
                ("slow", slow),
                ("slope", slope),
                ("positive_di", positive),
                ("negative_di", negative),
                ("adx", adx),
            )
        )

    return context.compute(
        "native_historical_regime", tuple(parameters.model_dump(mode="json").values()), build
    )
