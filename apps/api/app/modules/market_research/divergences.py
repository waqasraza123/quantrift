from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.evidence import evidence, observation_id
from app.modules.market_research.lifecycle import pattern_lifecycle
from app.modules.market_research.schemas import (
    PatternObservation,
    ResearchEvidence,
    SwingObservation,
)


def classify_divergence(
    side: str,
    price_delta: Decimal,
    oscillator_delta: Decimal,
    price_tolerance: Decimal,
    oscillator_tolerance: Decimal,
) -> str | None:
    if abs(price_delta) <= price_tolerance:
        if side == "low" and oscillator_delta < -oscillator_tolerance:
            return "equal_low_momentum_disagreement"
        if side == "high" and oscillator_delta > oscillator_tolerance:
            return "equal_high_momentum_disagreement"
        return None
    if side == "low":
        if price_delta < -price_tolerance and oscillator_delta > oscillator_tolerance:
            return "regular_bullish_divergence"
        if price_delta > price_tolerance and oscillator_delta < -oscillator_tolerance:
            return "hidden_bullish_divergence"
    elif side == "high":
        if price_delta > price_tolerance and oscillator_delta < -oscillator_tolerance:
            return "regular_bearish_divergence"
        if price_delta < -price_tolerance and oscillator_delta > oscillator_tolerance:
            return "hidden_bearish_divergence"
    return None


def oscillator_tolerance(
    name: str,
    first: SwingObservation,
    second: SwingObservation,
    config: ResearchConfiguration,
) -> Decimal | None:
    if name == "rsi":
        return config.rsi_tolerance
    if name == "ppo":
        return config.ppo_tolerance
    first_atr, second_atr = first.indicators.get("atr"), second.indicators.get("atr")
    if first_atr is None or second_atr is None:
        return None
    return max(first_atr, second_atr) * config.macd_atr_tolerance


def corresponding_pairs(
    swings: tuple[SwingObservation, ...],
    config: ResearchConfiguration,
) -> list[tuple[SwingObservation, SwingObservation]]:
    result = []
    for side in ("low", "high"):
        points = [
            swing
            for swing in swings
            if swing.kind == side
            and (swing.status == "confirmed" or not config.require_confirmed_swings)
        ]
        for first, second in zip(points, points[1:], strict=False):
            separation = second.index - first.index
            observable = (
                second.available_at
                if config.require_confirmed_swings
                else second.candle.available_at
            )
            if first.invalidated_at is not None and first.invalidated_at <= observable:
                continue
            if config.min_swing_separation <= separation <= config.max_swing_separation:
                result.append((first, second))
    return result


def detect_divergences(
    candles: list[Candle],
    swings: tuple[SwingObservation, ...],
    config: ResearchConfiguration,
) -> tuple[list[PatternObservation], list[ResearchEvidence]]:
    patterns: list[PatternObservation] = []
    facts: list[ResearchEvidence] = []
    for first, second in corresponding_pairs(swings, config):
        tolerance = max(first.tolerance, second.tolerance)
        for oscillator in ("rsi", "macd_line", "macd_histogram", "ppo"):
            initial, later = first.indicators.get(oscillator), second.indicators.get(oscillator)
            oscillator_delta_tolerance = oscillator_tolerance(oscillator, first, second, config)
            if initial is None or later is None or oscillator_delta_tolerance is None:
                continue
            kind = classify_divergence(
                second.kind,
                second.price - first.price,
                later - initial,
                tolerance,
                oscillator_delta_tolerance,
            )
            if kind is None:
                continue
            observed = (
                max(first.available_at, second.available_at)
                if config.require_confirmed_swings
                else max(first.candle.available_at, second.candle.available_at)
            )
            references = [candles[first.index], candles[second.index]]
            if second.confirmation_candle and config.require_confirmed_swings:
                references.append(candles[second.index + config.swing_right])
            fact = evidence(
                f"{kind}:{oscillator}",
                f"{oscillator} changed from {initial} to {later} at corresponding price pivots; "
                "this is a momentum relationship, without a directional prediction.",
                references,
                {
                    "first_price": first.price,
                    "second_price": second.price,
                    "first_oscillator": initial,
                    "second_oscillator": later,
                    "price_tolerance": tolerance,
                    "oscillator_tolerance": oscillator_delta_tolerance,
                    "separation_candles": second.index - first.index,
                    "first_relative_volume": first.indicators.get("relative_volume"),
                    "second_relative_volume": second.indicators.get("relative_volume"),
                },
                "pattern",
                observed,
            )
            status, invalidated, expires = pattern_lifecycle(
                candles, second, second.price, tolerance, config
            )
            if first.invalidated_at is not None and first.invalidated_at <= expires:
                status = "invalidated"
                invalidated = (
                    min(invalidated, first.invalidated_at) if invalidated else first.invalidated_at
                )
            patterns.append(
                PatternObservation(
                    id=observation_id(
                        "divergence", first.id, second.id, oscillator, config.model_dump_json()
                    ),
                    kind=kind,
                    timeframe=candles[-1].timeframe,
                    oscillator=oscillator,
                    side=second.kind,
                    pivots=(first, second),
                    first_observable_at=observed,
                    confirmed_at=second.confirmed_at
                    if first.status == second.status == "confirmed"
                    else None,
                    invalidated_at=invalidated,
                    expires_at=expires,
                    status=status,
                    tolerance=tolerance,
                    level=second.price,
                    evidence_ids=(fact.id,),
                    measurements={
                        "oscillator_delta": later - initial,
                        "price_delta": second.price - first.price,
                    },
                )
            )
            facts.append(fact)
        differences: dict[str, Decimal] = {}
        for name in ("rsi", "macd_line", "macd_histogram", "ppo"):
            previous_value = first.indicators.get(name)
            current_value = second.indicators.get(name)
            threshold = oscillator_tolerance(name, first, second, config)
            if previous_value is not None and current_value is not None and threshold is not None:
                if abs(current_value - previous_value) > threshold:
                    differences[name] = current_value - previous_value
        if any(delta > 0 for delta in differences.values()) and any(
            delta < 0 for delta in differences.values()
        ):
            facts.append(
                evidence(
                    "oscillator_disagreement",
                    "Oscillators changed in opposing directions at the same price pivots.",
                    [candles[first.index], candles[second.index]],
                    {name: delta for name, delta in differences.items()},
                    "contradiction",
                    max(first.available_at, second.available_at)
                    if config.require_confirmed_swings
                    else max(first.candle.available_at, second.candle.available_at),
                )
            )
    return patterns, facts
