from decimal import Decimal

from app.modules.indicators.native.cache import Bundle, Series
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import BandsParameters, SqueezeParameters
from app.modules.indicators.native.rolling import extrema, regression_endpoint
from app.modules.indicators.native.trend import bands


def squeeze(context: CalculationContext, parameters: SqueezeParameters) -> Bundle:
    def build() -> Bundle:
        bb = bands(
            context, BandsParameters(period=parameters.period, multiplier=parameters.bb_multiplier)
        )
        basis = context.statistics(parameters.period).get("mean")
        spans = context.atr(parameters.period, parameters.smoothing)
        high = extrema(context.source("high"), parameters.period, True)
        low = extrema(context.source("low"), parameters.period, False)
        source = context.source("close")
        compression: list[Decimal | None] = []
        durations: list[Decimal | None] = []
        releases: list[Decimal | None] = []
        duration = 0
        previous_level = 0
        detrended: list[Decimal | None] = []
        for index, (upper, lower, mean, span) in enumerate(
            zip(bb.get("upper"), bb.get("lower"), basis, spans, strict=True)
        ):
            if upper is None or lower is None or mean is None or span is None:
                compression.append(None)
                durations.append(None)
                releases.append(None)
                previous_level = duration = 0
            else:
                level = 0
                for candidate, multiplier in (
                    (3, parameters.inner_multiplier),
                    (2, parameters.middle_multiplier),
                    (1, parameters.outer_multiplier),
                ):
                    if upper < mean + span * multiplier and lower > mean - span * multiplier:
                        level = candidate
                        break
                duration = duration + 1 if level else 0
                compression.append(Decimal(level))
                durations.append(Decimal(duration))
                releases.append(Decimal(int(previous_level > 0 and level == 0)))
                previous_level = level
            top, bottom, price = high[index], low[index], source[index]
            detrended.append(
                price - (((top + bottom) / 2 + mean) / 2)
                if top is not None and bottom is not None and mean is not None and price is not None
                else None
            )
        momentum: Series = regression_endpoint(tuple(detrended), parameters.period)
        return Bundle(
            (
                ("momentum", momentum),
                ("compression", tuple(compression)),
                ("duration", tuple(durations)),
                ("release", tuple(releases)),
            )
        )

    return context.compute("ttm_squeeze", tuple(parameters.model_dump(mode="json").values()), build)
