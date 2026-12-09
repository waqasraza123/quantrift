from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar, cast

from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.indicator_studio.contracts import (
    Category,
    IndicatorDefinition,
    IndicatorInstance,
    OutputDefinition,
    Reading,
    Scalar,
    StudioConfiguration,
)
from app.modules.indicators.native import measurements, oscillators, squeeze, trend
from app.modules.indicators.native.cache import Bundle
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import (
    ATRParameters,
    AverageParameters,
    BandsParameters,
    DMIParameters,
    MomentumParameters,
    Parameters,
    NoParameters,
    SimpleAverageParameters,
    PercentileParameters,
    RegimeParameters,
    RSIParameters,
    SqueezeParameters,
    StatisticsParameters,
    StructureParameters,
    TrendMagicParameters,
    WindowParameters,
    ZoneParameters,
)
from app.modules.indicators.native.regime import regime

P = TypeVar("P", bound=Parameters)


@dataclass(frozen=True)
class RegisteredIndicator:
    definition: IndicatorDefinition
    parameter_type: type[Parameters]
    calculate: Callable[[CalculationContext, Parameters], Bundle] | None
    required: Callable[[Parameters], int]
    explanation: Callable[[tuple[Reading, ...], bool, dict[str, Scalar]], str] | None = None

    def validate(self, values: dict[str, Scalar]) -> Parameters:
        try:
            return self.parameter_type.model_validate(values)
        except ValidationError as error:
            raise AppError(
                422,
                "invalid_indicator_parameters",
                f"Invalid parameters for {self.definition.name}: {error.errors(include_input=False)[0]['msg']}",
            ) from error


class IndicatorRegistry:
    def __init__(self) -> None:
        self.indicators: dict[str, RegisteredIndicator] = {}

    def register(
        self,
        identifier: str,
        name: str,
        category: Category,
        parameters: type[P],
        calculate: Callable[[CalculationContext, P], Bundle] | None,
        required: Callable[[P], int],
        outputs: tuple[OutputDefinition, ...],
        *,
        description: str,
        compatibility: str,
        pane: str = "price",
        inputs: tuple[str, ...] = ("close",),
        band_fill: tuple[str, str] | None = None,
        explanation: Callable[[tuple[Reading, ...], bool, dict[str, Scalar]], str] | None = None,
    ) -> None:
        if identifier in self.indicators:
            raise ValueError(f"Duplicate indicator identifier: {identifier}")
        definition = IndicatorDefinition(
            id=identifier,
            name=name,
            category=category,
            parameter_schema=parameters.model_json_schema(),
            defaults=parameters().model_dump(mode="json"),
            inputs=inputs,
            outputs=outputs,
            compatible_panes=("price",)
            if pane == "price"
            else ("oscillator", "volume")
            if pane == "volume"
            else ("oscillator",),
            default_pane=identifier if pane == "oscillator" else pane,
            description=description,
            compatibility=compatibility,
            band_fill=band_fill,
            warmup_description=f"Parameter-dependent; default requires {required(parameters())} eligible candles.",
        )

        def invoke(context: CalculationContext, parsed: Parameters) -> Bundle:
            if calculate is None:
                raise ValueError(
                    "Research overlays are resolved through the existing research engine"
                )
            return calculate(context, cast(P, parsed))

        self.indicators[identifier] = RegisteredIndicator(
            definition,
            parameters,
            invoke if calculate else None,
            lambda parsed: required(cast(P, parsed)),
            explanation,
        )

    def get(self, identifier: str) -> RegisteredIndicator:
        found = self.indicators.get(identifier)
        if found is None:
            raise AppError(422, "unknown_native_indicator", "Choose a registered native indicator.")
        return found

    def validate_configuration(self, configuration: StudioConfiguration) -> StudioConfiguration:
        panes = {pane.id: pane for pane in configuration.panes}
        normalized: list[IndicatorInstance] = []
        for instance in configuration.indicators:
            registered = self.get(instance.indicator_id)
            parsed = registered.validate(instance.parameters)
            if panes[instance.pane_id].kind not in registered.definition.compatible_panes:
                raise AppError(
                    422,
                    "incompatible_indicator_pane",
                    f"{registered.definition.name} is not compatible with this pane.",
                )
            normalized.append(
                instance.model_copy(update={"parameters": parsed.model_dump(mode="json")})
            )
        return configuration.model_copy(update={"indicators": tuple(normalized)})


def output(identifier: str, unit: str = "price", visualization: str = "line") -> OutputDefinition:
    return OutputDefinition.model_validate(
        {
            "id": identifier,
            "name": identifier.replace("_", " ").title(),
            "unit": unit,
            "visualization": visualization,
        }
    )


def default_registry() -> IndicatorRegistry:
    registry = IndicatorRegistry()
    register = registry.register
    register(
        "ema",
        "Exponential moving average",
        "trend",
        AverageParameters,
        trend.ema,
        lambda p: p.period,
        (output("value"),),
        description="Recursive exponential average with explicit seed semantics.",
        compatibility="First valid source seed by default; SMA seed is the legacy-compatible alternative.",
    )
    register(
        "sma",
        "Simple moving average",
        "trend",
        SimpleAverageParameters,
        trend.sma,
        lambda p: p.period,
        (output("value"),),
        description="Arithmetic mean over consecutive completed observations.",
        compatibility="Consecutive observations with explicit source; first value requires a full window.",
    )
    register(
        "bollinger_bands",
        "Bollinger Bands",
        "volatility",
        BandsParameters,
        trend.bands,
        lambda p: p.period,
        tuple(
            output(
                name,
                "percent" if name == "bandwidth" else "ratio" if name == "percent_b" else "price",
                "state" if name in {"bandwidth", "percent_b"} else "line",
            )
            for name in ("basis", "upper", "lower", "bandwidth", "percent_b")
        ),
        description="Population-deviation bands, bandwidth percentage and Percent B.",
        compatibility="Reuses canonical population rolling statistics; zero denominators are unavailable.",
        band_fill=("upper", "lower"),
    )
    register(
        "trend_magic",
        "Trend Magic",
        "trend",
        TrendMagicParameters,
        trend.trend_magic,
        lambda p: max(p.cci_period, p.atr_period),
        (output("value"), output("cci", "index", "state")),
        description="Stateful CCI-directed trailing candidates initialized from price.",
        compatibility="Supplied formula; SMA true-range smoothing by default, RMA optional.",
        inputs=("open", "high", "low", "close"),
    )
    momentum_variants: tuple[
        tuple[str, Callable[[CalculationContext, MomentumParameters], Bundle]], ...
    ] = (("macd", oscillators.momentum), ("ppo", oscillators.ppo))
    for identifier, function in momentum_variants:
        register(
            identifier,
            identifier.upper(),
            "momentum",
            MomentumParameters,
            function,
            lambda p: p.slow + p.signal - 1,
            tuple(
                output(
                    name,
                    "percent" if identifier == "ppo" else "price",
                    "histogram" if name == "histogram" else "line",
                )
                for name in ("line", "signal", "histogram")
            ),
            description="Independent oscillator line, signal average and difference histogram.",
            compatibility="Explicit first-value or SMA EMA initialization; sign and histogram sign stay distinct.",
            pane="oscillator",
        )
    register(
        "rsi",
        "Wilder RSI",
        "momentum",
        RSIParameters,
        oscillators.rsi,
        lambda p: p.period + 1,
        (output("value", "index"),),
        description="Wilder/RMA smoothed gains and losses.",
        compatibility="New explicit RMA variant; existing arithmetic RSI stays unchanged. Flat prices produce 50.",
        pane="oscillator",
    )
    register(
        "atr",
        "Average true range",
        "volatility",
        ATRParameters,
        measurements.atr,
        lambda p: p.period,
        (output("value"), output("percent", "percent", "state")),
        description="Native true range with selectable SMA or Wilder smoothing.",
        compatibility="SMA option matches legacy ATR; RMA is the native default.",
        pane="oscillator",
        inputs=("high", "low", "close"),
    )
    register(
        "dmi_adx",
        "ADX / DMI",
        "momentum",
        DMIParameters,
        oscillators.dmi,
        lambda p: p.di_period + p.adx_period,
        tuple(
            output(name, "index") for name in ("positive_di", "negative_di", "adx", "adx_change")
        ),
        description="Wilder directional movement and smoothed directional strength.",
        compatibility="Initial directional movement is unavailable; flat true range yields zero directional values.",
        pane="oscillator",
        inputs=("high", "low", "close"),
    )
    register(
        "ttm_squeeze",
        "TTM Squeeze",
        "volatility",
        SqueezeParameters,
        squeeze.squeeze,
        lambda p: 2 * p.period - 1,
        (
            output("momentum", "price", "histogram"),
            output("compression", "level", "state"),
            output("duration", "candles", "state"),
            output("release", "boolean", "state"),
        ),
        description="Exclusive BB/KC containment levels and rolling endpoint regression momentum.",
        compatibility="SMA close center, smoothed true range KC width, strict two-band containment; release is non-directional.",
        pane="oscillator",
        inputs=("high", "low", "close"),
    )
    for identifier, title, selected in (
        ("relative_volume", "Relative volume", "relative"),
        ("volume_zscore", "Volume Z-score", "zscore"),
    ):

        def volume_calculation(
            context: CalculationContext, parameters: WindowParameters, key: str = selected
        ) -> Bundle:
            return Bundle((("value", measurements.relative_volume(context, parameters).get(key)),))

        register(
            identifier,
            title,
            "volume",
            WindowParameters,
            volume_calculation,
            lambda p: p.period + 1,
            (output("value", "ratio" if selected == "relative" else "standard_deviations"),),
            description="Current volume compared with the preceding completed observations.",
            compatibility="Current observation is excluded from the baseline; zero or missing baselines are unavailable.",
            pane="oscillator",
            inputs=("volume",),
        )
    register(
        "price_zscore",
        "Price & normalized deviation",
        "statistics",
        StatisticsParameters,
        measurements.statistics,
        lambda p: max(p.period, p.ema_period, p.atr_period),
        (
            output("zscore", "standard_deviations"),
            output("ema_distance_percent", "percent", "state"),
            output("atr_normalized_distance", "atr", "state"),
        ),
        description="Population price Z-score and EMA distance in percent and ATR units.",
        compatibility="Price statistical sample includes the measured observation; constant variance is unavailable.",
        pane="oscillator",
    )
    register(
        "volatility_percentile",
        "Historical volatility percentile",
        "statistics",
        PercentileParameters,
        measurements.volatility_percentile,
        lambda p: p.period + p.lookback,
        (output("value", "percentile"), output("measurement", "price", "state")),
        description="Current volatility ranked against preceding completed volatility measurements.",
        compatibility="Exact lookback excludes current value; ties are configurable midrank or weak rank.",
        pane="oscillator",
    )
    register(
        "candle_anatomy",
        "Candle anatomy",
        "statistics",
        NoParameters,
        measurements.anatomy,
        lambda p: 1,
        tuple(
            output(name, "percent" if "percent" in name else "price", "state")
            for name in (
                "range",
                "body",
                "body_percent",
                "upper_wick_percent",
                "lower_wick_percent",
            )
        ),
        description="Range, body and wick measurements for eligible candles.",
        compatibility="Zero-range fractions are zero. Anatomy does not establish participant intentions.",
        pane="price",
        inputs=("open", "high", "low", "close"),
    )
    register(
        "volume",
        "Recorded volume",
        "volume",
        NoParameters,
        measurements.volume,
        lambda p: 1,
        (output("value", "volume", "histogram"),),
        description="Recorded candle volume in its provider units.",
        compatibility="Missing volume remains unavailable.",
        pane="volume",
        inputs=("volume",),
    )
    register(
        "historical_market_regime",
        "Historical EMA / DMI regime",
        "research_intelligence",
        RegimeParameters,
        regime,
        lambda p: max(p.slow + p.slope_bars, p.di_period + p.adx_period),
        tuple(
            output(name, "index", "state")
            for name in (
                "classification",
                "fast",
                "middle",
                "slow",
                "slope",
                "positive_di",
                "negative_di",
                "adx",
            )
        ),
        description="Native-frame EMA alignment, slope and Wilder ADX/DMI historical classification.",
        compatibility="Versioned requested EMA/DMI variant; existing Phase 2 structure regime is preserved.",
        pane="price",
    )
    research_variants: tuple[tuple[str, str, type[StructureParameters]], ...] = (
        ("historical_price_zones", "Historical price zones", ZoneParameters),
        ("confirmed_market_structure", "Confirmed market structure", StructureParameters),
        (
            "historical_oscillator_disagreement",
            "Historical oscillator disagreement",
            StructureParameters,
        ),
    )
    for identifier, name, parameter_type in research_variants:
        register(
            identifier,
            name,
            "historical_structure",
            parameter_type,
            None,
            lambda p: p.lookback,
            (),
            description="Confirmation-aware evidence from the existing historical research detectors.",
            compatibility="Existing Phase 2 pivot/pattern semantics retained; retrospective backplots identify availability.",
            inputs=("open", "high", "low", "close"),
        )
    from app.modules.indicator_studio.range_position import register as register_range_position

    register_range_position(registry)
    return registry


REGISTRY = default_registry()
