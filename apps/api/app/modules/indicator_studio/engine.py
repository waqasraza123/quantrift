import hashlib
import json
from decimal import Decimal, localcontext
from typing import Literal
from threading import Event

from app.core.errors import AppError
from app.modules.candles.timeframes import timeframe_duration
from app.modules.indicator_studio.contracts import (
    CALCULATION_VERSION,
    CalculationRequest,
    CalculationResponse,
    HistoricalCandle,
    HistoricalZone,
    IndicatorOverlay,
    IndicatorResult,
    NumericalSeries,
    Reading,
    RegimeReading,
)
from app.modules.indicator_studio.datasets import HistoricalFrame, calculation_scope, validate_frame
from app.modules.indicator_studio.narratives import dashboard, explain, explain_regime
from app.modules.indicator_studio.registry import IndicatorRegistry
from app.modules.indicator_studio.research import HistoricalResearchAdapter
from app.modules.indicators.native.cache import CalculationCache, Series
from app.modules.indicators.native.context import CalculationContext
from app.modules.indicators.native.parameters import (
    RegimeParameters,
    StructureParameters,
    ZoneParameters,
    MomentumParameters,
    RSIParameters,
)
from app.modules.indicators.native.regime import regime
from app.modules.indicators.native.oscillators import momentum, rsi
from app.modules.market_research.schemas import SwingObservation, PatternObservation


def selected_readings(outputs: tuple[tuple[str, Series], ...]) -> tuple[Reading, ...]:
    return tuple(
        Reading(
            output_id=name,
            value=values[-1] if values else None,
            previous_value=values[-2] if len(values) > 1 else None,
        )
        for name, values in outputs
    )


def calculate_observation(
    request: CalculationRequest,
    main: HistoricalFrame,
    comparisons: tuple[HistoricalFrame, ...],
    registry: IndicatorRegistry,
    cache: CalculationCache,
    budget: int,
    max_overlays: int,
    stop: Event | None = None,
) -> CalculationResponse:
    validate_frame(main, request, primary=True)
    for comparison in comparisons:
        validate_frame(comparison, request, primary=False)
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        blocked = main.quality.status in {"GAPPED", "STALE", "CONFLICTED"}
        rows = main.candles if not blocked else []
        context = CalculationContext(rows, calculation_scope(main), cache, budget, stop)
        research = HistoricalResearchAdapter(
            rows, request.observation_at, main.quality.conflict_ids
        )
        results: list[IndicatorResult] = []
        zones: tuple[HistoricalZone, ...] = ()
        swings: tuple[SwingObservation, ...] = ()
        patterns: tuple[PatternObservation, ...] = ()
        overlays: list[IndicatorOverlay] = []
        research_instances = sum(
            registry.get(item.indicator_id).calculate is None
            for item in request.configuration.indicators
        )
        if research_instances > max_overlays:
            raise AppError(
                422,
                "native_overlay_limit",
                "Reduce historical overlay instances to fit the configured object budget.",
            )
        per_instance_limit = max(1, max_overlays // max(1, research_instances))
        structure_label = "No eligible confirmed structure has been selected."
        window = min(request.candle_limit, len(rows))
        for instance in request.configuration.indicators:
            context.check_cancelled()
            registered = registry.get(instance.indicator_id)
            parameters = registered.validate(instance.parameters)
            required = registered.required(parameters)
            normalized = parameters.model_dump(mode="json")
            identity = hashlib.sha256(
                json.dumps(
                    [
                        context.identity,
                        registered.definition.id,
                        registered.definition.calculation_version,
                        normalized,
                    ],
                    sort_keys=True,
                    default=str,
                ).encode()
            ).hexdigest()
            status: Literal["missing_data", "warmup", "ready"] = (
                "missing_data" if not rows else "warmup" if len(rows) < required else "ready"
            )
            values: tuple[Reading, ...] = ()
            series: tuple[NumericalSeries, ...] = ()
            message = "Eligible historical research evidence is unavailable."
            if registered.calculate and rows:
                bundle = registered.calculate(context, parameters)
                values = selected_readings(bundle.outputs)
                if status == "ready" and (not values or all(item.value is None for item in values)):
                    status = "missing_data"
                series = tuple(
                    NumericalSeries(output_id=name, values=tuple(points[-window:]))
                    for name, points in bundle.outputs
                )
                message = (
                    registered.explanation(values, status == "ready", normalized)
                    if registered.explanation
                    else explain(instance.indicator_id, values, status == "ready", normalized)
                )
            elif rows and isinstance(parameters, StructureParameters):
                context.work += len(rows) * 100
                if context.work > budget:
                    raise AppError(
                        422,
                        "indicator_workload_exceeded",
                        "Reduce historical structure instances or lookback.",
                    )
                artifacts = research.resolve(parameters)
                research_frame = artifacts.frame
                status = "ready" if research_frame.quality.status == "READY" else "missing_data"
                confirmed = tuple(
                    item
                    for item in research_frame.structure.swings
                    if item.status == "confirmed" and item.available_at <= request.observation_at
                )
                eligible_patterns = tuple(
                    item
                    for item in research_frame.patterns
                    if item.first_observable_at <= request.observation_at
                )
                if isinstance(parameters, ZoneParameters):
                    instance_zones = tuple(
                        zone.model_copy(update={"id": f"{instance.id}:{zone.id}"})
                        for zone in artifacts.zones[: min(4, per_instance_limit)]
                    )
                    overlays.append(IndicatorOverlay(instance_id=instance.id, zones=instance_zones))
                    zones = (*zones, *instance_zones)[:4]
                    values = (Reading(output_id="zone_count", value=Decimal(len(instance_zones))),)
                    message = f"{len(instance_zones)} non-overlapping historical zones met distinct confirmed-pivot requirements. Scores describe historical importance only."
                else:
                    is_structure = instance.indicator_id == "confirmed_market_structure"
                    selected_swings = (
                        confirmed[-max(1, per_instance_limit // 2) :] if is_structure else ()
                    )
                    selected_patterns = tuple(
                        item
                        for item in eligible_patterns
                        if (item.oscillator is None) == is_structure
                    )
                    remaining = per_instance_limit - len(selected_swings)
                    selected_patterns = selected_patterns[-remaining:] if remaining else ()
                    overlays.append(
                        IndicatorOverlay(
                            instance_id=instance.id,
                            swings=selected_swings,
                            patterns=selected_patterns,
                        )
                    )
                    swings = tuple(
                        dict((item.id, item) for item in (*swings, *selected_swings)).values()
                    )[-max_overlays:]
                    patterns = tuple(
                        dict((item.id, item) for item in (*patterns, *selected_patterns)).values()
                    )[-max_overlays:]
                    values = (
                        Reading(output_id="confirmed_pivots", value=Decimal(len(confirmed))),
                        Reading(output_id="pattern_count", value=Decimal(len(eligible_patterns))),
                    )
                    message = f"Confirmed historical structure: {research_frame.structure.label}. Pivot labels retain their event and confirmation timestamps; oscillator disagreements use the unchanged Phase 2 formulas."
                    structure_label = message
            results.append(
                IndicatorResult(
                    instance_id=instance.id,
                    indicator_id=instance.indicator_id,
                    calculation_identity=identity,
                    parameters=normalized,
                    status=status,
                    required_candles=required,
                    available_candles=len(rows),
                    series=series,
                    readings=values,
                    explanation=message,
                    evidence_id=f"native:{identity}:{instance.id}",
                    warnings=()
                    if status == "ready"
                    else (
                        "Required warmup, finalized history or numerical inputs are unavailable.",
                    ),
                )
            )
        selected_zones: list[HistoricalZone] = []
        for group in sorted(overlays, key=lambda item: str(item.instance_id)):
            for zone in group.zones:
                if len(selected_zones) < 4 and all(
                    zone.upper < previous.lower or zone.lower > previous.upper
                    for previous in selected_zones
                ):
                    selected_zones.append(zone)
        zones = tuple(selected_zones)
        regimes: list[RegimeReading] = []
        comparison_parameters = next(
            (
                RegimeParameters.model_validate(item.parameters)
                for item in request.configuration.indicators
                if item.id == request.configuration.comparison_regime_instance_id
                and item.indicator_id == "historical_market_regime"
            ),
            RegimeParameters(),
        )
        for frame in comparisons:
            eligible = (
                frame.candles
                if frame.quality.status not in {"GAPPED", "STALE", "CONFLICTED"}
                else []
            )
            native = CalculationContext(
                eligible, calculation_scope(frame), cache, max(1, budget - context.work), stop
            )
            measurements = (
                selected_readings(regime(native, comparison_parameters).outputs) if eligible else ()
            )
            label, message = explain_regime(measurements)
            if eligible:
                oscillator = momentum(native, MomentumParameters())
                rsi_values = rsi(native, RSIParameters()).get()
                measurements += (
                    Reading(output_id="rsi", value=rsi_values[-1] if len(eligible) >= 15 else None),
                )
                measurements += tuple(
                    Reading(
                        output_id=f"macd_{key}", value=values[-1] if len(eligible) >= 34 else None
                    )
                    for key, values in oscillator.outputs
                )
            regimes.append(
                RegimeReading.model_validate(
                    {
                        "parameters": {
                            **comparison_parameters.model_dump(mode="json"),
                            "rsi_period": 14,
                            "macd_fast": 12,
                            "macd_slow": 26,
                            "macd_signal": 9,
                        },
                        "timeframe": frame.identity.timeframe,
                        "observation_at": request.observation_at,
                        "available_at": eligible[-1].timestamp
                        + timeframe_duration(frame.identity.timeframe)
                        if eligible
                        else None,
                        "classification": label,
                        "explanation": message,
                        "values": measurements,
                        "quality": frame.quality,
                    }
                )
            )
            context.work += native.work
            context.hits += native.hits
            context.calculations += native.calculations
        identities = [
            CALCULATION_VERSION,
            comparison_parameters.model_dump_json(),
            context.identity,
            *[
                calculation_scope(frame)
                for frame in sorted(comparisons, key=lambda item: item.identity.timeframe.value)
            ],
            *[
                f"{item.instance_id}:{item.calculation_identity}"
                for item in sorted(results, key=lambda item: str(item.instance_id))
            ],
        ]
        total_identity = hashlib.sha256(json.dumps(identities).encode()).hexdigest()
        duration = timeframe_duration(request.timeframe)
        warnings = [
            "Historical native indicators; Pine Script parity has not been established.",
            "Historical overlay annotations are bounded; older observations may be omitted.",
        ]
        if main.quality.status != "READY":
            warnings.append(
                f"Dataset status: {main.quality.status}. Numerical readiness is evaluated separately per indicator."
            )
        context.check_cancelled()
        return CalculationResponse(
            dataset=main.identity,
            comparison_datasets=tuple(frame.identity for frame in comparisons),
            quality=main.quality,
            candles=tuple(
                HistoricalCandle(
                    id=row.id,
                    timestamp=row.timestamp,
                    available_at=row.timestamp + duration,
                    open=row.open,
                    high=row.high,
                    low=row.low,
                    close=row.close,
                    volume=row.volume,
                )
                for row in rows[-window:]
            )
            if window
            else (),
            indicators=tuple(results),
            regimes=tuple(regimes),
            zones=zones,
            swings=swings,
            patterns=patterns,
            overlay_instances=tuple(overlays),
            intelligence=dashboard(tuple(results), tuple(regimes), structure_label),
            research_snapshot_id=request.research_snapshot_id,
            calculation_identity=total_identity,
            numerical_cache_hits=context.hits,
            dependency_calculations=context.calculations,
            warnings=tuple(warnings),
        )
