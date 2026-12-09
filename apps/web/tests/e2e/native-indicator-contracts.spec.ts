import { restoreResearchConfiguration } from "../../src/lib/indicator-studio/restore";
import type { NativeObservationEvidence } from "../../src/lib/indicator-studio/types";
import { nativeDefinitions } from "./fixtures/nativeStudioFixtures";
import { test, expect } from "@playwright/test";
import {
  calculationKey,
  eligibleCalculation,
} from "../../src/lib/indicator-studio/identity";
import type { NativeCalculationRequest } from "../../src/lib/indicator-studio/types";
import {
  nativeConfiguration,
  nativeResult,
} from "./fixtures/nativeStudioFixtures";

function request(): NativeCalculationRequest {
  return {
    workspace_id: "workspace",
    symbol_id: "symbol",
    source_id: "source",
    timeframe: "5m",
    observation_at: "2026-05-10T10:35:00.000Z",
    configuration: structuredClone(nativeConfiguration),
    candle_limit: 500,
    warmup_candles: 1000,
  };
}

test("numerical identity ignores appearance, visibility, pane sizes and order", () => {
  const original = request(),
    changed = request();
  changed.configuration.indicators[0].appearance.color = "#ffffff";
  changed.configuration.indicators[0].visible = false;
  changed.configuration.panes[0].height = 600;
  changed.configuration.theme = "light";
  expect(calculationKey(original)).toBe(calculationKey(changed));
  changed.configuration.indicators[0].parameters.period = 50;
  expect(calculationKey(original)).not.toBe(calculationKey(changed));
});

test("workspace, dataset, cutoff and array lengths are response fences", () => {
  const selected = request();
  expect(eligibleCalculation(nativeResult(selected), selected)).toBe(true);
  for (const key of ["workspace_id", "symbol_id", "source_id"] as const) {
    const foreign = nativeResult(selected);
    foreign.dataset[key] = "foreign";
    expect(eligibleCalculation(foreign, selected)).toBe(false);
  }
  const future = nativeResult(selected);
  future.candles.at(-1)!.available_at = "2026-05-10T11:00:00Z";
  expect(eligibleCalculation(future, selected)).toBe(false);
  const unaligned = nativeResult(selected);
  unaligned.indicators[0].series[0].values.pop();
  expect(eligibleCalculation(unaligned, selected)).toBe(false);
});

test("saved research restores original parameters and warmup while keeping appearance separate", () => {
  const selected = request();
  const current = structuredClone(nativeConfiguration);
  current.indicators[0].appearance.color = "#ffffff";
  const evidence: NativeObservationEvidence = {
    version: "native_observation_v1",
    observation_at: selected.observation_at,
    dataset_identity: "original",
    calculation_identity: "original-calculation",
    configuration: {
      timeframe: "5m",
      candle_limit: 100,
      warmup_candles: 777,
      comparison_timeframes: ["4h"],
    },
    datasets: [],
    indicators: [
      {
        instance_id: current.indicators[0].id,
        indicator_id: "ema",
        calculation_version: "native_indicators_v1",
        parameters: {
          period: 50,
          source: "close",
          initialization: "first_value",
        },
        status: "ready",
        readings: [],
        explanation: "Original saved reading.",
        definition: nativeDefinitions[0],
      },
    ],
    regimes: [],
    zones: [],
    swings: [],
    patterns: [],
    limitations: [],
  };
  const restored = restoreResearchConfiguration(
    current,
    evidence,
    nativeConfiguration,
  );
  expect(restored.indicators[0].parameters.period).toBe(50);
  expect(restored.indicators[0].appearance.color).toBe("#ffffff");
  expect(restored.warmup_candles).toBe(777);
  expect(restored.history_candles).toBe(100);
  expect(current.indicators[0].parameters.period).toBe(20);
});
