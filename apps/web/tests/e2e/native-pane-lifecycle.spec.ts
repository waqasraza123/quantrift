import { expect, test } from "@playwright/test";
import type { IChartApi } from "lightweight-charts";
import { NativePaneManager } from "../../src/lib/indicator-studio/panes";
import { NativeSeriesRegistry } from "../../src/lib/indicator-studio/series";
import {
  nativeConfiguration,
  nativeDefinitions,
  nativeResult,
} from "./fixtures/nativeStudioFixtures";
import type { NativeCalculationRequest } from "../../src/lib/indicator-studio/types";

class Pane {
  height = 150;
  constructor(readonly collection: Pane[]) {}
  setPreserveEmptyPane() {}
  getHeight() {
    return this.height;
  }
  setHeight(height: number) {
    this.height = height;
  }
  paneIndex() {
    return this.collection.indexOf(this);
  }
  moveTo(index: number) {
    this.collection.splice(this.paneIndex(), 1);
    this.collection.splice(index, 0, this);
  }
}

function chartFixture() {
  const panes: Pane[] = [];
  panes.push(new Pane(panes));
  const series: {
    dataWrites: number;
    pane: Pane;
    options: Record<string, unknown>;
    applyOptions: (options: Record<string, unknown>) => void;
    setData: () => void;
    getPane: () => Pane;
    moveToPane: (index: number) => void;
  }[] = [];
  let creates = 0,
    removes = 0;
  const chart = {
    panes: () => panes,
    addPane: () => {
      const pane = new Pane(panes);
      panes.push(pane);
      return pane;
    },
    removePane: (index: number) => panes.splice(index, 1),
    addSeries: (
      _definition: unknown,
      options: Record<string, unknown>,
      index = 0,
    ) => {
      creates++;
      const item = {
        dataWrites: 0,
        pane: panes[index],
        options,
        applyOptions(value: Record<string, unknown>) {
          this.options = { ...this.options, ...value };
        },
        setData() {
          this.dataWrites++;
        },
        getPane() {
          return this.pane;
        },
        moveToPane(index: number) {
          this.pane = panes[index];
        },
      };
      series.push(item);
      return item;
    },
    removeSeries: () => {
      removes++;
    },
  };
  return {
    chart: chart as unknown as IChartApi,
    series,
    panes,
    counts: () => ({ creates, removes }),
  };
}

test("series survive appearance changes and pane movement while numerical data stays unchanged", () => {
  const fixture = chartFixture();
  const manager = new NativePaneManager(fixture.chart),
    registry = new NativeSeriesRegistry(fixture.chart, manager);
  const configuration = structuredClone(nativeConfiguration);
  const request: NativeCalculationRequest = {
    workspace_id: "workspace",
    symbol_id: "symbol",
    source_id: "source",
    timeframe: "5m",
    observation_at: "2026-05-10T10:35:00Z",
    configuration,
    candle_limit: 500,
    warmup_candles: 1000,
  };
  const response = nativeResult(request);
  registry.sync(configuration, nativeDefinitions, response);
  const first = fixture.series[0];
  configuration.indicators[0].appearance.color = "#ffffff";
  configuration.indicators[0].visible = false;
  registry.sync(configuration, nativeDefinitions, response);
  expect(fixture.counts().creates).toBe(1);
  expect(first.dataWrites).toBe(1);
  expect(first.options.visible).toBe(false);
  const shorter = {
    ...response,
    candles: response.candles.slice(-30),
    indicators: response.indicators.map((indicator) => ({
      ...indicator,
      series: indicator.series.map((series) => ({
        ...series,
        values: series.values.slice(-30),
      })),
    })),
  };
  registry.sync(configuration, nativeDefinitions, shorter);
  expect(first.dataWrites).toBe(2);
  expect(fixture.counts().creates).toBe(1);
  configuration.panes.push({
    id: "momentum",
    title: "Momentum",
    kind: "oscillator",
    height: 100,
    collapsed: false,
  });
  manager.sync(configuration.panes);
  expect(fixture.panes).toHaveLength(2);
  configuration.panes[1].collapsed = true;
  manager.sync(configuration.panes);
  expect(fixture.panes[1].height).toBe(30);
  configuration.panes = configuration.panes.slice(0, 1);
  manager.sync(configuration.panes);
  expect(fixture.panes).toHaveLength(1);
  configuration.indicators = [];
  registry.sync(configuration, nativeDefinitions, response);
  expect(fixture.counts().removes).toBe(1);
  registry.clear();
  manager.clear();
  expect(registry.objectCount()).toBe(0);
});
