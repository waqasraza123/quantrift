import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.modules.indicator_studio.contracts import CalculationResponse, IndicatorResult, Reading
from app.modules.indicators.native import CALCULATION_VERSION
from app.modules.research_scanner.contracts import (
    DISCOVERY_VERSION,
    DiscoveryConfiguration,
    DiscoveryEvidence,
    EventCategory,
)


@dataclass(frozen=True)
class Discovery:
    category: EventCategory
    explanation: str
    supporting: tuple[str, ...]


def find_indicator(result: CalculationResponse, identifier: str) -> IndicatorResult | None:
    return next(
        (
            item
            for item in result.indicators
            if item.indicator_id == identifier and item.status == "ready"
        ),
        None,
    )


def reading(result: CalculationResponse, identifier: str, output: str) -> Reading | None:
    indicator = find_indicator(result, identifier)
    return (
        next((value for value in indicator.readings if value.output_id == output), None)
        if indicator
        else None
    )


def value(result: CalculationResponse, identifier: str, output: str) -> Decimal | None:
    item = reading(result, identifier, output)
    return item.value if item else None


def discover(
    result: CalculationResponse, configuration: DiscoveryConfiguration
) -> tuple[Discovery, ...]:
    if result.quality.status not in {"READY", "INSUFFICIENT_DATA"} or not result.candles:
        return ()
    events: list[Discovery] = []

    def add(category: EventCategory, explanation: str, *identifiers: str) -> None:
        support = tuple(
            item.evidence_id
            for item in result.indicators
            if item.indicator_id in identifiers and item.status == "ready"
        )
        if support:
            events.append(Discovery(category, explanation, support))

    regime = reading(result, "historical_market_regime", "classification")
    if (
        regime
        and regime.value is not None
        and regime.previous_value is not None
        and regime.value != regime.previous_value
    ):
        item = find_indicator(result, "historical_market_regime")
        labels = {
            Decimal(0): "sideways",
            Decimal(1): "uptrend",
            Decimal(-1): "downtrend",
            Decimal(2): "transition",
        }
        add(
            EventCategory.REGIME_TRANSITION,
            f"The native historical classification changed from {labels.get(regime.previous_value, 'unavailable')} to {labels.get(regime.value, 'unavailable')}. {item.explanation if item else ''}",
            "historical_market_regime",
        )
    compression = value(result, "ttm_squeeze", "compression")
    release = value(result, "ttm_squeeze", "release")
    duration = value(result, "ttm_squeeze", "duration")
    if compression is not None and compression > 0 and duration is not None:
        add(
            EventCategory.COMPRESSION,
            f"Both Bollinger Bands were contained in the configured Keltner Channel; compression level was {compression} and had lasted {duration} completed candles. Compression alone describes no direction.",
            "ttm_squeeze",
        )
    if release == 1:
        add(
            EventCategory.COMPRESSION,
            "Bollinger Bands left their previous Keltner containment during this completed historical candle. A compression release does not establish directional movement.",
            "ttm_squeeze",
            "bollinger_bands",
        )
    bandwidth = reading(result, "bollinger_bands", "bandwidth")
    if (
        bandwidth
        and bandwidth.value is not None
        and bandwidth.previous_value is not None
        and bandwidth.previous_value > 0
        and bandwidth.value / bandwidth.previous_value
        >= Decimal(str(configuration.bandwidth_growth_threshold))
    ):
        growth = 100 * (bandwidth.value / bandwidth.previous_value - 1)
        add(
            EventCategory.EXPANSION,
            f"Bollinger bandwidth increased by {growth:.2f}% between completed historical observations. Measured volatility expansion alone does not establish direction.",
            "bollinger_bands",
        )
    relative = value(result, "relative_volume", "value")
    if relative is not None and relative >= Decimal(str(configuration.relative_volume_threshold)):
        add(
            EventCategory.VOLUME,
            f"Recorded volume was {relative:.2f} times the average of the preceding completed candles, excluding the selected observation.",
            "relative_volume",
        )
    zscore = value(result, "price_zscore", "zscore")
    if zscore is not None and abs(zscore) >= Decimal(str(configuration.zscore_threshold)):
        add(
            EventCategory.PRICE_EXTREME,
            f"Price was {abs(zscore):.2f} rolling population standard deviations {'above' if zscore > 0 else 'below'} its configured average. This measurement does not establish that a reversal will occur.",
            "price_zscore",
        )
    histogram = reading(result, "macd", "histogram")
    rsi = reading(result, "rsi", "value")
    if (
        histogram
        and rsi
        and histogram.value is not None
        and histogram.previous_value is not None
        and rsi.value is not None
        and rsi.previous_value is not None
    ):
        macd_delta = histogram.value - histogram.previous_value
        rsi_delta = rsi.value - rsi.previous_value
        if macd_delta * rsi_delta < 0:
            add(
                EventCategory.MOMENTUM,
                f"MACD histogram changed by {macd_delta:.5f}, while RSI changed by {rsi_delta:.2f}; these historical momentum measurements moved in different directions. They are correlated measurements rather than independent predictive evidence.",
                "macd",
                "rsi",
            )
    changed = [
        item
        for item in result.swings
        if item.status == "confirmed" and item.available_at == result.candles[-1].available_at
    ]
    structural_patterns = [
        item
        for item in result.patterns
        if item.status == "confirmed"
        and item.kind.startswith(("structural_break", "failed_break"))
        and max(item.first_observable_at, item.confirmed_at or item.first_observable_at)
        == result.candles[-1].available_at
    ]
    if structural_patterns:
        add(
            EventCategory.STRUCTURE,
            "Historical structural changes became confirmed at this observation: "
            + ", ".join(item.kind.replace("_", " ") for item in structural_patterns)
            + ". Confirmation timing is preserved independently from original pivot times.",
            "confirmed_market_structure",
        )
    elif changed:
        add(
            EventCategory.STRUCTURE,
            "Confirmed historical pivots became available at this observation: "
            + ", ".join(
                item.relation.replace("_", " ").replace("equal ", "approximately equal ")
                for item in changed
            )
            + ". Their original pivot candles precede their confirmation availability.",
            "confirmed_market_structure",
        )
    regimes = {
        item.classification
        for item in result.regimes
        if item.classification != "insufficient_history"
    }
    if len(regimes) > 1:
        add(
            EventCategory.TIMEFRAMES,
            "Native completed historical timeframes had different regime classifications: "
            + "; ".join(
                f"{item.timeframe.value}: {item.classification} at {item.available_at.isoformat() if item.available_at else 'unavailable'}"
                for item in result.regimes
            )
            + ". No combined predictive confidence is assigned.",
            "historical_market_regime",
        )
    adx_change = value(result, "dmi_adx", "adx_change")
    adx = value(result, "dmi_adx", "adx")
    if (
        adx is not None
        and adx_change is not None
        and abs(adx_change) >= Decimal(str(configuration.adx_change_threshold))
    ):
        add(
            EventCategory.STRENGTH,
            f"ADX changed by {adx_change:.2f} to {adx:.2f} across completed historical observations. ADX measures directional strength, not direction or future profitability.",
            "dmi_adx",
        )
    atr = value(result, "atr", "value")
    candle = result.candles[-1]
    if atr is not None and atr > 0:
        multiple = (candle.high - candle.low) / atr
        if multiple >= Decimal(str(configuration.range_atr_threshold)):
            add(
                EventCategory.RANGE,
                f"The completed candle range was {multiple:.2f} times configured ATR. This is a historical range comparison and does not establish market participant intentions.",
                "atr",
                "candle_anatomy",
            )
    return tuple(events)


def observation_identity(
    result: CalculationResponse, event: Discovery, configuration: DiscoveryConfiguration
) -> str:
    candle = result.candles[-1]
    normalized = configuration.model_dump(
        mode="json", exclude={"universe", "watchlist_id", "datasets", "max_datasets"}
    )
    normalized["timeframes"] = sorted(normalized["timeframes"])
    revisions = sorted(
        (item.timeframe.value, item.fingerprint)
        for item in (result.dataset, *result.comparison_datasets)
    )
    data = [
        str(result.dataset.workspace_id),
        str(result.dataset.source_id),
        str(result.dataset.symbol_id),
        result.dataset.exchange,
        result.dataset.market,
        result.dataset.timeframe.value,
        candle.available_at.isoformat(),
        event.category.value,
        CALCULATION_VERSION,
        normalized,
        revisions,
        DISCOVERY_VERSION,
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def evidence(
    result: CalculationResponse, event: Discovery, configuration: DiscoveryConfiguration
) -> dict[str, Any]:
    payload = {
        "native_observation_at": result.candles[-1].available_at.isoformat(),
        "discovery_version": DISCOVERY_VERSION,
        "calculation_version": CALCULATION_VERSION,
        "calculation_identity": result.calculation_identity,
        "configuration": configuration.model_dump(mode="json"),
        "dataset": result.dataset.model_dump(mode="json"),
        "comparison_datasets": [
            item.model_dump(mode="json") for item in result.comparison_datasets
        ],
        "quality": result.quality.model_dump(mode="json"),
        "readings": [
            {key: val for key, val in item.model_dump(mode="json").items() if key != "series"}
            for item in result.indicators
        ],
        "regimes": [item.model_dump(mode="json") for item in result.regimes],
        "zones": [item.model_dump(mode="json") for item in result.zones],
        "swings": [item.model_dump(mode="json") for item in result.swings[-12:]],
        "supporting_evidence": list(event.supporting),
        "contradictory_evidence": list(result.intelligence.contradictions),
        "limitations": list(result.intelligence.limitations),
    }
    return DiscoveryEvidence.model_validate(payload).model_dump(mode="json")
