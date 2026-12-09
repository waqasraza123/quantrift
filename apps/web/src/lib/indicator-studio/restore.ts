import { timeframes } from "../terminal/types";
import {
  nativeAppearance,
  type NativeObservationEvidence,
  type StudioConfiguration,
} from "./types";

export function restoreResearchConfiguration(
  current: StudioConfiguration,
  evidence: NativeObservationEvidence,
  complete: StudioConfiguration,
): StudioConfiguration {
  const panes = [...complete.panes];
  const indicators = evidence.indicators.map((stored) => {
    const existing = current.indicators.find(
      (item) => item.id === stored.instance_id,
    );
    const template = complete.indicators.find(
      (item) => item.indicator_id === stored.indicator_id,
    );
    const preferred =
      existing &&
      panes.some(
        (pane) =>
          pane.id === existing.pane_id &&
          stored.definition.compatible_panes.includes(pane.kind),
      )
        ? existing.pane_id
        : template?.pane_id;
    let paneId =
      preferred ||
      panes.find((pane) =>
        stored.definition.compatible_panes.includes(pane.kind),
      )?.id;
    if (!paneId && panes.length < 8) {
      paneId = `restored-${panes.length}`;
      panes.push({
        id: paneId,
        title: stored.definition.name,
        kind: stored.definition.compatible_panes[0],
        height: 150,
        collapsed: false,
      });
    }
    if (!paneId)
      throw new Error(
        "The saved observation needs an unavailable compatible pane.",
      );
    return {
      id: stored.instance_id,
      indicator_id: stored.indicator_id,
      calculation_version: "native_indicators_v1" as const,
      parameters: { ...stored.parameters },
      appearance: existing?.appearance ||
        template?.appearance || { ...nativeAppearance },
      visible: true,
      pane_id: paneId,
    };
  });
  const frames = Array.isArray(evidence.configuration.comparison_timeframes)
    ? evidence.configuration.comparison_timeframes.filter(
        (value): value is (typeof timeframes)[number] =>
          typeof value === "string" &&
          timeframes.some((frame) => frame === value),
      )
    : current.comparison_timeframes;
  const binding = evidence.configuration.comparison_regime_instance_id;
  return {
    ...current,
    indicators,
    panes: panes.filter(
      (pane) =>
        pane.kind === "price" ||
        indicators.some((indicator) => indicator.pane_id === pane.id),
    ),
    comparison_timeframes: frames.length ? frames.slice(0, 3) : ["4h"],
    comparison_regime_instance_id:
      typeof binding === "string" &&
      indicators.some(
        (item) =>
          item.id === binding &&
          item.indicator_id === "historical_market_regime",
      )
        ? binding
        : null,
    warmup_candles:
      typeof evidence.configuration.warmup_candles === "number"
        ? Math.max(0, Math.min(2000, evidence.configuration.warmup_candles))
        : current.warmup_candles,
    history_candles:
      typeof evidence.configuration.candle_limit === "number"
        ? Math.max(20, Math.min(2000, evidence.configuration.candle_limit))
        : current.history_candles,
  };
}
