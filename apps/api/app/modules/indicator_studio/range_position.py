from typing import TYPE_CHECKING

from app.modules.indicator_studio.contracts import OutputDefinition, Reading, Scalar
from app.modules.indicators.native.cache import Bundle
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import WindowParameters
from app.modules.indicators.native.rolling import extrema

if TYPE_CHECKING:
    from app.modules.indicator_studio.registry import IndicatorRegistry


def calculate(context: CalculationContext, parameters: WindowParameters) -> Bundle:
    def build() -> Bundle:
        highs = extrema(context.source("high"), parameters.period, True)
        lows = extrema(context.source("low"), parameters.period, False)
        closes = context.source("close")
        values = tuple(
            100 * (close - low) / (high - low)
            if close is not None and high is not None and low is not None and high != low
            else None
            for close, high, low in zip(closes, highs, lows, strict=True)
        )
        return Bundle((("value", values),))

    return context.compute("range_position", (parameters.period,), build)


def explain(values: tuple[Reading, ...], ready: bool, parameters: dict[str, Scalar]) -> str:
    value = values[0].value if values else None
    if not ready or value is None:
        return "Eligible history or a nonzero historical price range is unavailable."
    return f"Close was at {value:.4f} percent of the preceding-and-current {parameters['period']}-candle high/low range. This location is descriptive."


def register(registry: "IndicatorRegistry") -> None:
    registry.register(
        "range_position",
        "Historical range position",
        "statistics",
        WindowParameters,
        calculate,
        lambda parameters: parameters.period,
        (OutputDefinition(id="value", name="Range position", unit="percent"),),
        pane="oscillator",
        inputs=("high", "low", "close"),
        description="Developer extension example: close location within a completed rolling high/low range.",
        compatibility="Native extension v1; current candle included. Zero range is unavailable.",
        explanation=explain,
    )
