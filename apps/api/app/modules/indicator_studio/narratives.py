from decimal import Decimal

from app.modules.indicator_studio.contracts import (
    IndicatorResult,
    ObservationIntelligence,
    Reading,
    RegimeReading,
    Scalar,
)


def reading(values: tuple[Reading, ...], key: str) -> Reading | None:
    return next((item for item in values if item.output_id == key), None)


def explain(
    identifier: str, values: tuple[Reading, ...], ready: bool, parameters: dict[str, Scalar]
) -> str:
    if not ready:
        return (
            "Warmup, missing numerical inputs or a zero denominator leave this reading unavailable."
        )
    measurements = {item.output_id: item.value for item in values}
    primary = measurements.get("value")
    formatted = {
        key: format(value, ".6g") if value is not None else "unavailable"
        for key, value in measurements.items()
    }
    if identifier in {"macd", "ppo"}:
        histogram = reading(values, "histogram")
        if histogram is None or histogram.value is None:
            return "Oscillator signal history is incomplete."
        current, previous = histogram.value, histogram.previous_value
        contracting = (
            previous is not None and abs(current) < abs(previous) and current * previous > 0
        )
        polarity = "Positive" if current > 0 else "Negative" if current < 0 else "Zero"
        if contracting:
            return f"{polarity} {identifier.upper()} histogram magnitude is decreasing; the difference between the oscillator and its signal line is narrowing. The oscillator line's sign is a separate measurement."
        if previous is None:
            change = "A preceding eligible comparison is unavailable."
        elif current * previous < 0:
            change = "The histogram changed sign relative to the preceding eligible observation."
        elif abs(current) > abs(previous):
            change = "Histogram magnitude is increasing."
        elif abs(current) < abs(previous):
            change = "Histogram magnitude is decreasing."
        else:
            change = "Histogram magnitude is unchanged."
        return (
            f"{polarity} {identifier.upper()} histogram describes the oscillator's difference "
            f"from its signal average. {change} The oscillator line's sign is separate."
        )
    if identifier == "rsi" and primary is not None:
        item = reading(values, "value")
        rising = (
            item is not None and item.previous_value is not None and primary > item.previous_value
        )
        return (
            "Smoothed recent losses still outweigh gains, although RSI is recovering."
            if primary < 50 and rising
            else "Smoothed recent gains outweigh losses."
            if primary > 50
            else "Smoothed recent losses outweigh gains."
            if primary < 50
            else "Smoothed gains and losses are balanced; a constant-price window is assigned the explicit neutral value."
        )
    if identifier in {"ema", "sma"} and primary is not None:
        return f"The {parameters.get('period')}-observation {identifier.upper()} of {parameters.get('source')} was {primary:.6g}. It summarizes eligible history with the displayed initialization settings."
    if identifier == "bollinger_bands":
        return f"Population-deviation bands were centered at {formatted.get('basis', 'unavailable')}, with upper {formatted.get('upper', 'unavailable')} and lower {formatted.get('lower', 'unavailable')}. Bandwidth was {formatted.get('bandwidth', 'unavailable')} percent; Percent B was {formatted.get('percent_b', 'unavailable')}. Zero-width bands leave Percent B unavailable."
    if identifier == "atr":
        return f"Average true range was {formatted.get('value', 'unavailable')}, or {formatted.get('percent', 'unavailable')} percent of close, using {parameters.get('smoothing')} smoothing over {parameters.get('period')} observations. This describes historical range rather than direction."
    if identifier == "volume" and primary is not None:
        return f"The selected completed candle recorded {primary} volume in the source's units. Total volume alone does not establish participant intentions."
    if identifier == "relative_volume" and primary is not None:
        return f"Recorded volume was {primary:.4f} times the average of the preceding {parameters.get('period')} completed candles; the current candle is excluded from that baseline."
    if identifier in {"price_zscore", "volume_zscore"}:
        value = measurements.get("zscore", primary)
        if value is None:
            return "The reference variance is zero or missing; a Z-score is unavailable."
        source = "Price" if identifier == "price_zscore" else "Recorded volume"
        direction = "above" if value >= 0 else "below"
        return f"{source} was {abs(value):.4f} population standard deviations {direction} its reference mean. This measurement does not establish that a reversal will occur."
    if identifier == "volatility_percentile" and primary is not None:
        return f"The selected historical volatility measurement has percentile rank {primary:.4f} against the preceding {parameters.get('lookback')} eligible measurements, excluding itself, using {parameters.get('tie_method')} ties. This is a rank, not a forecast."
    if identifier == "ttm_squeeze":
        level, release = measurements.get("compression"), measurements.get("release")
        return f"{'No BB/KC compression was established' if not level else f'Both Bollinger Bands satisfy compression level {level}'}. {'Compression has released; release alone has no direction.' if release else 'Compression and regression momentum are independent measurements.'}"
    if identifier == "trend_magic":
        return f"The selected line was {formatted.get('value', 'unavailable')} with CCI {formatted.get('cci', 'unavailable')}. The stateful line follows the CCI-selected low-minus-ATR or high-plus-ATR candidate, preserving the appropriate maximum or minimum of the preceding valid line. Initialization uses a price candidate."
    if identifier == "dmi_adx":
        return f"Positive DI was {formatted.get('positive_di', 'unavailable')}, negative DI {formatted.get('negative_di', 'unavailable')}, and ADX {formatted.get('adx', 'unavailable')}, with historical change {formatted.get('adx_change', 'unavailable')}. Directional movement compares consecutive highs and lows. ADX summarizes the smoothed magnitude of directional imbalance; it does not by itself identify direction."
    if identifier == "candle_anatomy":
        return "Body and wick proportions describe the recorded candle range. They do not establish participant intentions; zero-range fractions are explicitly zero."
    if identifier == "historical_market_regime":
        return explain_regime(values)[1]
    return "These values were calculated from eligible finalized candles using the displayed source, parameters, initialization and calculation version. Missing or zero-denominator outputs remain unavailable."


def explain_regime(values: tuple[Reading, ...]) -> tuple[str, str]:
    state = reading(values, "classification")
    code = state.value if state else None
    if code is None:
        return (
            "insufficient_history",
            "Eligible native timeframe history is insufficient for the configured EMA slope and ADX/DMI measurements.",
        )
    if code == 1:
        return (
            "uptrend",
            "Shorter moving averages were above longer moving averages, the middle EMA was rising, positive directional movement exceeded negative directional movement, and ADX met the configured strength threshold.",
        )
    if code == -1:
        return (
            "downtrend",
            "Shorter moving averages were below longer moving averages, the middle EMA was falling, negative directional movement exceeded positive directional movement, and ADX met the configured strength threshold.",
        )
    if code == 0:
        return (
            "sideways",
            "ADX was below the configured directional-strength threshold; the historical window is classified as sideways under this versioned rule.",
        )
    return (
        "transition",
        "Moving-average order, slope and directional movement provided conflicting evidence, so a consistent historical trend classification could not be established.",
    )


def dashboard(
    indicators: tuple[IndicatorResult, ...], regimes: tuple[RegimeReading, ...], structure: str
) -> ObservationIntelligence:
    def section(identifiers: set[str], fallback: str) -> str:
        selected = next(
            (
                item
                for item in indicators
                if item.indicator_id in identifiers and item.status == "ready"
            ),
            None,
        )
        return selected.explanation if selected else fallback

    directional = {
        item.classification for item in regimes if item.classification in {"uptrend", "downtrend"}
    }
    contradictions = []
    if len(directional) > 1:
        contradictions.append(
            "Eligible historical timeframes have opposing directional classifications."
        )
    frame_momentum = []
    for frame in regimes:
        histogram = reading(frame.values, "macd_histogram")
        oscillator = reading(frame.values, "rsi")
        if (
            histogram
            and oscillator
            and histogram.value is not None
            and oscillator.value is not None
        ):
            frame_momentum.append((histogram.value, oscillator.value))
    if any(histogram > 0 for histogram, _ in frame_momentum) and any(
        histogram < 0 for histogram, _ in frame_momentum
    ):
        contradictions.append(
            "MACD histogram signs differ across eligible native historical timeframes."
        )
    if any(value > 50 for _, value in frame_momentum) and any(
        value < 50 for _, value in frame_momentum
    ):
        contradictions.append(
            "Eligible timeframe RSI readings lie on different sides of their midpoint."
        )
    macd = next(
        (item for item in indicators if item.indicator_id == "macd" and item.status == "ready"),
        None,
    )
    rsi = next(
        (item for item in indicators if item.indicator_id == "rsi" and item.status == "ready"), None
    )
    if macd and rsi:
        histogram, oscillator = reading(macd.readings, "histogram"), reading(rsi.readings, "value")
        if (
            histogram
            and oscillator
            and histogram.value is not None
            and oscillator.value is not None
            and histogram.value * (oscillator.value - Decimal(50)) < 0
        ):
            contradictions.append(
                "MACD histogram direction and RSI's position relative to its midpoint describe different historical conditions."
            )
    return ObservationIntelligence(
        structure=structure,
        momentum=section({"macd", "ppo", "rsi"}, "No ready momentum reading is selected."),
        agreement="Historical measurements disagree; review the contradictory evidence."
        if contradictions
        else "Available measurements are listed independently; agreement is not independent statistical evidence.",
        volume=section(
            {"relative_volume", "volume_zscore"},
            "No ready relative-volume measurement is selected.",
        ),
        volatility=section(
            {"volatility_percentile", "ttm_squeeze", "atr"},
            "No ready volatility measurement is selected.",
        ),
        deviation=section(
            {"price_zscore"}, "No ready statistical-deviation measurement is selected."
        ),
        contradictions=tuple(contradictions),
        limitations=(
            "Historical description only; no future probability, allocation or execution instruction.",
            "Correlated indicators are not independent evidence.",
            "Pine source and exported comparison values were not supplied; TradingView parity is unverified.",
        ),
    )
