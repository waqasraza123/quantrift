from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.divergences import corresponding_pairs
from app.modules.market_research.evidence import candle_reference, evidence, observation_id
from app.modules.market_research.lifecycle import pattern_lifecycle
from app.modules.market_research.schemas import (
    PatternObservation,
    PatternStatus,
    ResearchEvidence,
    SwingObservation,
)
from app.modules.market_research.series import ResearchSeries


def detect_double_structures(
    candles: list[Candle],
    swings: tuple[SwingObservation, ...],
    config: ResearchConfiguration,
) -> tuple[list[PatternObservation], list[ResearchEvidence]]:
    patterns: list[PatternObservation] = []
    facts: list[ResearchEvidence] = []
    for first, second in corresponding_pairs(swings, config):
        tolerance = max(first.tolerance, second.tolerance)
        if abs(second.price - first.price) > tolerance:
            continue
        between = candles[first.index + 1 : second.index]
        atr = second.indicators.get("atr")
        if not between or atr is None or atr <= 0:
            continue
        recovery = (
            max(bar.high for bar in between) - max(first.price, second.price)
            if second.kind == "low"
            else min(first.price, second.price) - min(bar.low for bar in between)
        )
        if recovery < atr * config.double_pattern_recovery_atr:
            continue
        kind = "double_bottom" if second.kind == "low" else "double_top"
        available = (
            max(first.available_at, second.available_at)
            if config.require_confirmed_swings
            else max(first.candle.available_at, second.candle.available_at)
        )
        values: dict[str, Decimal | str | int | None] = {
            "first_price": first.price,
            "second_price": second.price,
            "price_difference": second.price - first.price,
            "tolerance": tolerance,
            "separation_candles": second.index - first.index,
            "intervening_recovery": recovery,
            "first_rsi": first.indicators.get("rsi"),
            "second_rsi": second.indicators.get("rsi"),
            "first_macd_line": first.indicators.get("macd_line"),
            "second_macd_line": second.indicators.get("macd_line"),
            "first_macd_histogram": first.indicators.get("macd_histogram"),
            "second_macd_histogram": second.indicators.get("macd_histogram"),
            "first_relative_volume": first.indicators.get("relative_volume"),
            "second_relative_volume": second.indicators.get("relative_volume"),
        }
        referenced = candles[first.index : second.index + 1]
        if second.confirmation_candle and config.require_confirmed_swings:
            referenced = candles[first.index : second.index + config.swing_right + 1]
        fact = evidence(
            kind,
            "Approximately equal price pivots separated by an observed recovery. "
            "Confirmed pivots do not confirm a reversal.",
            referenced,
            values,
            "pattern",
            available,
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
                id=observation_id(kind, first.id, second.id, config.model_dump_json()),
                kind=kind,
                timeframe=candles[-1].timeframe,
                side=second.kind,
                pivots=(first, second),
                first_observable_at=available,
                confirmed_at=second.confirmed_at
                if first.status == second.status == "confirmed"
                else None,
                status=status,
                invalidated_at=invalidated,
                expires_at=expires,
                level=second.price,
                tolerance=tolerance,
                evidence_ids=(fact.id,),
                measurements=values,
            )
        )
        facts.append(fact)
    return patterns, facts


def boundary_close_location(
    candle: Candle, pivot: SwingObservation
) -> Literal["outside", "inside", "boundary_zone"]:
    distance = candle.close - pivot.price if pivot.kind == "high" else pivot.price - candle.close
    if distance > pivot.tolerance:
        return "outside"
    if distance < -pivot.tolerance:
        return "inside"
    return "boundary_zone"


def detect_boundary_breaks(
    candles: list[Candle],
    swings: tuple[SwingObservation, ...],
    series: ResearchSeries,
    config: ResearchConfiguration,
) -> tuple[list[PatternObservation], list[ResearchEvidence]]:
    patterns: list[PatternObservation] = []
    facts: list[ResearchEvidence] = []
    duration = timeframe_duration(Timeframe(candles[-1].timeframe))
    for side in ("low", "high"):
        boundaries = [
            point for point in swings if point.kind == side and point.status == "confirmed"
        ]
        for boundary_index, pivot in enumerate(boundaries):
            if pivot.confirmed_at is None:
                continue
            next_confirmation = (
                boundaries[boundary_index + 1].confirmed_at
                if boundary_index + 1 < len(boundaries)
                else None
            )
            start = pivot.index + config.swing_right + 1
            index = start
            while index < len(candles):
                bar = candles[index]
                observed = candle_reference(bar).available_at
                if observed >= pivot.confirmed_at + duration * config.pattern_expiry_bars:
                    break
                if next_confirmation is not None and observed > next_confirmation:
                    break
                excursion = (
                    bar.high > pivot.price + pivot.tolerance
                    if side == "high"
                    else bar.low < pivot.price - pivot.tolerance
                )
                if not excursion:
                    index += 1
                    continue

                first = index
                returned: int | None = None
                accepted: int | None = None
                beyond = 0
                consecutive = 0
                longest_consecutive = 0
                boundary_zone_candles = 0
                end = first
                superseded_at: datetime | None = None
                expires = observed + duration * config.pattern_expiry_bars
                for cursor in range(first, len(candles)):
                    closed = candle_reference(candles[cursor]).available_at
                    if closed > expires:
                        break
                    if next_confirmation is not None and closed > next_confirmation:
                        superseded_at = next_confirmation
                        break
                    end = cursor
                    location = boundary_close_location(candles[cursor], pivot)
                    if location == "outside":
                        beyond += 1
                        consecutive += 1
                        longest_consecutive = max(longest_consecutive, consecutive)
                        if consecutive >= config.breakout_acceptance_bars and accepted is None:
                            accepted = cursor
                    elif location == "inside":
                        returned = cursor
                        break
                    else:
                        consecutive = 0
                        boundary_zone_candles += 1
                    if next_confirmation is not None and closed == next_confirmation:
                        superseded_at = next_confirmation
                        break
                values: dict[str, Decimal | str | int | None] = {
                    "boundary": pivot.price,
                    "excursion_high": bar.high,
                    "excursion_low": bar.low,
                    "first_close": bar.close,
                    "closed_beyond_candles": beyond,
                    "longest_consecutive_closes": longest_consecutive,
                    "boundary_zone_candles": boundary_zone_candles,
                    "duration_beyond_seconds": beyond * int(duration.total_seconds()),
                    "relative_volume": series.relative_volume[first],
                    "rsi": series.rsi[first],
                    "macd_line": series.macd[first].line,
                    "macd_histogram": series.macd[first].histogram,
                    "excursion_type": "closed_beyond"
                    if boundary_close_location(bar, pivot) == "outside"
                    else "wick_only"
                    if boundary_close_location(bar, pivot) == "inside"
                    else "boundary_zone_close",
                    "return_inside_at": candle_reference(candles[returned]).available_at.isoformat()
                    if returned is not None
                    else None,
                }
                fact = evidence(
                    f"boundary_break_{side}",
                    "A finalized candle crossed or wicked beyond "
                    "a previously confirmed swing level.",
                    [
                        candles[pivot.index],
                        candles[pivot.index + config.swing_right],
                        *candles[first : end + 1],
                    ],
                    values,
                    "pattern",
                    candle_reference(candles[end]).available_at,
                )
                base_id = observation_id(
                    "boundary_break", pivot.id, bar.timestamp.isoformat(), config.model_dump_json()
                )
                invalidated = (
                    candle_reference(candles[returned]).available_at
                    if returned is not None
                    else superseded_at
                )
                status: PatternStatus = (
                    "invalidated"
                    if invalidated is not None
                    else "expired"
                    if candle_reference(candles[-1]).available_at >= expires
                    else "confirmed"
                    if accepted is not None
                    else "provisional"
                )
                patterns.append(
                    PatternObservation(
                        id=base_id,
                        kind=f"structural_break_{side}",
                        timeframe=bar.timeframe,
                        side=pivot.kind,
                        pivots=(pivot,),
                        first_observable_at=observed,
                        confirmed_at=candle_reference(candles[accepted]).available_at
                        if accepted is not None
                        else None,
                        invalidated_at=invalidated,
                        expires_at=expires,
                        status=status,
                        tolerance=pivot.tolerance,
                        level=pivot.price,
                        evidence_ids=(fact.id,),
                        measurements=values,
                    )
                )
                if returned is not None and returned - first <= config.breakout_failure_bars:
                    patterns.append(
                        PatternObservation(
                            id=observation_id(base_id, "failed"),
                            kind=f"failed_break_{side}",
                            timeframe=bar.timeframe,
                            side=pivot.kind,
                            pivots=(pivot,),
                            first_observable_at=invalidated or observed,
                            confirmed_at=invalidated,
                            expires_at=expires,
                            status="expired"
                            if candle_reference(candles[-1]).available_at >= expires
                            else "confirmed",
                            tolerance=pivot.tolerance,
                            level=pivot.price,
                            evidence_ids=(fact.id,),
                            measurements=values,
                        )
                    )
                facts.append(fact)
                index = end + 1
    return patterns, facts
