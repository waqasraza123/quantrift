from uuid import UUID, uuid5

from app.modules.indicator_studio.contracts import (
    Appearance,
    IndicatorInstance,
    PaneConfiguration,
    StudioConfiguration,
)
from app.modules.indicator_studio.registry import REGISTRY

TEMPLATE_NAMESPACE = UUID("d25d582a-36ba-5f2d-9dbb-77ee1a187a10")
TEMPLATE_SELECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "complete_intelligence": (
        "QuantRift Complete Intelligence",
        (
            "ema",
            "ema",
            "ema",
            "bollinger_bands",
            "trend_magic",
            "volume",
            "macd",
            "rsi",
            "ppo",
            "dmi_adx",
            "ttm_squeeze",
            "relative_volume",
            "volume_zscore",
            "price_zscore",
            "atr",
            "volatility_percentile",
            "volatility_percentile",
            "confirmed_market_structure",
            "historical_price_zones",
            "historical_oscillator_disagreement",
            "historical_market_regime",
            "candle_anatomy",
        ),
    ),
    "clean_structure": (
        "Clean Price Structure",
        ("ema", "ema", "ema", "volume", "confirmed_market_structure"),
    ),
    "momentum_research": ("Momentum Research", ("macd", "rsi", "ppo", "volume")),
    "volatility_research": (
        "Volatility Research",
        ("bollinger_bands", "atr", "ttm_squeeze", "volatility_percentile", "volatility_percentile"),
    ),
    "statistical_research": (
        "Statistical Research",
        ("price_zscore", "volume_zscore", "relative_volume", "volatility_percentile"),
    ),
    "historical_structure": (
        "Historical Structure",
        (
            "confirmed_market_structure",
            "historical_price_zones",
            "historical_oscillator_disagreement",
            "volume",
        ),
    ),
}


def template(identifier: str = "clean_structure") -> StudioConfiguration:
    _, selection = TEMPLATE_SELECTIONS[identifier]
    panes = [PaneConfiguration(id="price", title="Price", kind="price", height=420)]
    instances: list[IndicatorInstance] = []
    ema_count = percentile_count = 0
    for index, name in enumerate(selection):
        registered = REGISTRY.get(name)
        pane_id = {
            "volume": "volume",
            "macd": "macd",
            "rsi": "rsi",
            "ppo": "ppo",
            "ttm_squeeze": "squeeze",
            "dmi_adx": "directional",
        }.get(name, "statistics" if registered.definition.default_pane != "price" else "price")
        if identifier != "complete_intelligence" and name in {"atr", "volatility_percentile"}:
            pane_id = "atr" if name == "atr" else "percentiles"
        if pane_id not in {pane.id for pane in panes}:
            panes.append(
                PaneConfiguration(
                    id=pane_id,
                    title=pane_id.replace("_", " ").title(),
                    kind="volume" if pane_id == "volume" else "oscillator",
                )
            )
        parameters = dict(registered.definition.defaults)
        if name == "ema":
            parameters["period"] = (20, 50, 100)[ema_count]
            ema_count += 1
        if name == "volatility_percentile":
            parameters["metric"] = "atr" if percentile_count == 0 else "bandwidth"
            parameters["period"] = 14 if percentile_count == 0 else 20
            percentile_count += 1
        instances.append(
            IndicatorInstance(
                id=uuid5(TEMPLATE_NAMESPACE, f"{identifier}:{index}"),
                indicator_id=name,
                parameters=parameters,
                visible=not (
                    identifier == "complete_intelligence"
                    and name in {"relative_volume", "volume_zscore", "atr", "volatility_percentile"}
                ),
                pane_id=pane_id,
                appearance=Appearance(color=("#70c8b9", "#d6af69", "#889bda")[index % 3]),
            )
        )
    return REGISTRY.validate_configuration(
        StudioConfiguration(
            indicators=tuple(instances),
            panes=tuple(panes),
            comparison_regime_instance_id=next(
                (item.id for item in instances if item.indicator_id == "historical_market_regime"),
                None,
            ),
        )
    )
