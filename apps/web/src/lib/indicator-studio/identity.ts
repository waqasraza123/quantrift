import type {
  NativeCalculation,
  NativeCalculationRequest,
  NativePattern,
  StudioConfiguration,
} from "./types";

export function numericalConfiguration(configuration: StudioConfiguration) {
  return {
    version: configuration.version,
    comparison_regime_instance_id: configuration.comparison_regime_instance_id,
    comparison_timeframes: [...configuration.comparison_timeframes].sort(),
    indicators: configuration.indicators
      .map((instance) => ({
        id: instance.id,
        indicator_id: instance.indicator_id,
        calculation_version: instance.calculation_version,
        parameters: Object.fromEntries(
          Object.entries(instance.parameters).sort(([left], [right]) =>
            left.localeCompare(right),
          ),
        ),
      }))
      .sort((left, right) => left.id.localeCompare(right.id)),
  };
}

export function calculationKey(request: NativeCalculationRequest) {
  return JSON.stringify({
    ...request,
    configuration: numericalConfiguration(request.configuration),
  });
}

function eligiblePattern(pattern: NativePattern, cutoff: number): boolean {
  return (
    Date.parse(pattern.first_observable_at) <= cutoff &&
    (!pattern.confirmed_at || Date.parse(pattern.confirmed_at) <= cutoff) &&
    (!pattern.invalidated_at || Date.parse(pattern.invalidated_at) <= cutoff) &&
    (pattern.status !== "expired" ||
      Date.parse(pattern.expires_at) <= cutoff) &&
    pattern.pivots.every(
      (pivot) =>
        Date.parse(pivot.occurred_at) <= cutoff &&
        Date.parse(pivot.available_at) <= cutoff &&
        (!pivot.confirmed_at || Date.parse(pivot.confirmed_at) <= cutoff),
    )
  );
}

export function eligibleCalculation(
  response: NativeCalculation,
  request: NativeCalculationRequest,
): boolean {
  const dataset = response.dataset;
  const cutoff = Date.parse(request.observation_at);
  if (
    dataset.workspace_id !== request.workspace_id ||
    dataset.symbol_id !== request.symbol_id ||
    dataset.source_id !== request.source_id ||
    dataset.timeframe !== request.timeframe ||
    Date.parse(dataset.observation_at) !== cutoff ||
    response.research_snapshot_id !== (request.research_snapshot_id || null)
  )
    return false;
  return (
    response.comparison_datasets.every(
      (frame) =>
        frame.workspace_id === request.workspace_id &&
        frame.source_id === request.source_id &&
        frame.symbol_id === request.symbol_id &&
        Date.parse(frame.observation_at) === cutoff &&
        request.configuration.comparison_timeframes.includes(frame.timeframe),
    ) &&
    response.candles.every(
      (candle, index) =>
        Date.parse(candle.available_at) <= cutoff &&
        (index === 0 ||
          Date.parse(candle.timestamp) >
            Date.parse(response.candles[index - 1].timestamp)),
    ) &&
    response.indicators.every((indicator) =>
      indicator.series.every(
        (series) => series.values.length === response.candles.length,
      ),
    ) &&
    response.regimes.every(
      (regime) =>
        !regime.available_at || Date.parse(regime.available_at) <= cutoff,
    ) &&
    response.swings.every(
      (swing) =>
        swing.status === "confirmed" &&
        swing.confirmed_at !== null &&
        Date.parse(swing.confirmed_at) <= cutoff,
    ) &&
    response.patterns.every((pattern) => eligiblePattern(pattern, cutoff)) &&
    response.overlay_instances.every(
      (group) =>
        group.swings.every(
          (swing) =>
            swing.status === "confirmed" &&
            swing.confirmed_at !== null &&
            Date.parse(swing.confirmed_at) <= cutoff,
        ) &&
        group.patterns.every((pattern) => eligiblePattern(pattern, cutoff)) &&
        group.zones.every(
          (zone) =>
            Date.parse(zone.available_at) <= cutoff &&
            Date.parse(zone.observation_cutoff) === cutoff,
        ),
    ) &&
    response.zones.every(
      (zone) =>
        Date.parse(zone.available_at) <= cutoff &&
        Date.parse(zone.observation_cutoff) === cutoff,
    )
  );
}
