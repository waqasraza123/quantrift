import type {
  IndicatorDefinition,
  NativeCalculation,
  NativeCalculationRequest,
  StudioConfiguration,
} from "../../../src/lib/indicator-studio/types";
import { nativeAppearance } from "../../../src/lib/indicator-studio/types";

export const nativeConfiguration: StudioConfiguration = {
  version: "indicator_studio_v1",
  indicators: [
    {
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      indicator_id: "ema",
      calculation_version: "native_indicators_v1",
      parameters: {
        period: 20,
        source: "close",
        initialization: "first_value",
      },
      appearance: { ...nativeAppearance },
      visible: true,
      pane_id: "price",
    },
  ],
  panes: [
    {
      id: "price",
      title: "Price",
      kind: "price",
      height: 420,
      collapsed: false,
    },
  ],
  chart_type: "candles",
  dashboard_mode: "compact",
  theme: "dark",
  comparison_regime_instance_id: null,
  comparison_timeframes: ["4h"],
  toolbar_visible: true,
  history_candles: 500,
  warmup_candles: 1000,
  historical_context: null,
  drawings_visible: true,
  chart: {
    up_body: "#62c3b0",
    down_body: "#e68079",
    up_wick: "#62c3b0",
    down_wick: "#e68079",
    up_border: "#62c3b0",
    down_border: "#e68079",
    border_visible: false,
    auto_scale: true,
    grid_visible: true,
    price_scale: "linear",
  },
};

export const nativeDefinitions: IndicatorDefinition[] = [
  {
    id: "ema",
    name: "Exponential moving average",
    description: "Recursive exponential average with explicit seed semantics.",
    category: "trend",
    calculation_version: "native_indicators_v1",
    defaults: { period: 20, source: "close", initialization: "first_value" },
    parameter_schema: {
      type: "object",
      properties: {
        period: { type: "integer", title: "Period", minimum: 2, maximum: 500 },
        source: { enum: ["close", "open", "hlc3"] },
        initialization: { enum: ["first_value", "sma_seed"] },
      },
    },
    inputs: ["close"],
    outputs: [
      { id: "value", name: "Value", visualization: "line", unit: "price" },
    ],
    band_fill: null,
    compatible_panes: ["price"],
    default_pane: "price",
    warmup_description: "20 eligible completed candles by default.",
    quality_requirements: ["Finalized historical candles"],
    explanations: true,
    compatibility: "Native first-value seed; parity unverified.",
  },
  {
    id: "rsi",
    name: "Wilder RSI",
    description: "Wilder smoothed relative strength.",
    category: "momentum",
    calculation_version: "native_indicators_v1",
    defaults: { period: 14, source: "close" },
    parameter_schema: {
      type: "object",
      properties: {
        period: { type: "integer", title: "Period", minimum: 2, maximum: 500 },
        source: { enum: ["close", "open"] },
      },
    },
    inputs: ["close"],
    outputs: [
      { id: "value", name: "RSI", visualization: "line", unit: "index" },
    ],
    band_fill: null,
    compatible_panes: ["oscillator"],
    default_pane: "oscillator",
    warmup_description: "15 completed observations.",
    quality_requirements: ["Finalized historical candles"],
    explanations: true,
    compatibility: "Wilder RMA.",
  },
];

export function nativeResult(
  request: NativeCalculationRequest,
): NativeCalculation {
  const cutoff = Date.parse(request.observation_at);
  const duration =
    {
      "1m": 60,
      "5m": 300,
      "15m": 900,
      "30m": 1800,
      "1h": 3600,
      "4h": 14400,
      "1d": 86400,
    }[request.timeframe] * 1000;
  const last = Math.floor(cutoff / duration) * duration;
  const candles = Array.from({ length: 60 }, (_, index) => ({
    id: `fixture-${index}`,
    timestamp: new Date(last - (60 - index) * duration).toISOString(),
    available_at: new Date(last - (59 - index) * duration).toISOString(),
    open: String(100 + index),
    high: String(102 + index),
    low: String(99 + index),
    close: String(101 + index),
    volume: "10",
  }));
  const quality = {
    status: "READY",
    expected_candles: 60,
    available_candles: 60,
    missing_candles: 0,
    duplicate_candles: 0,
    last_closed_candle: candles.at(-1)!.timestamp,
    expected_last_closed_candle: candles.at(-1)!.timestamp,
    missing_timestamps: [],
    conflict_ids: [],
    invalid_candle_ids: [],
  };
  return {
    version: "indicator_studio_v1",
    dataset: {
      workspace_id: request.workspace_id,
      source_id: request.source_id,
      symbol_id: request.symbol_id,
      symbol: "EURUSD",
      exchange: "synthetic",
      market: "historical fixture",
      timeframe: request.timeframe,
      observation_at: request.observation_at,
      start_at: candles[0].timestamp,
      end_at: candles.at(-1)!.timestamp,
      fingerprint: `revision-${request.observation_at}`,
      candle_count: 60,
    },
    comparison_datasets: [],
    quality,
    candles,
    regimes: [],
    zones: [],
    swings: [],
    patterns: [],
    indicators: request.configuration.indicators.map((instance) => ({
      instance_id: instance.id,
      indicator_id: instance.indicator_id,
      calculation_version: instance.calculation_version,
      parameters: instance.parameters,
      calculation_identity: `${request.observation_at}:${instance.indicator_id}:${JSON.stringify(instance.parameters)}`,
      status: "ready",
      required_candles: 20,
      available_candles: 60,
      series: [
        { output_id: "value", values: candles.map((candle) => candle.close) },
      ],
      readings: [{ output_id: "value", value: "160", previous_value: "159" }],
      explanation: "Eligible finalized historical readings.",
      evidence_id: `native:${instance.id}`,
      warnings: [],
    })),
    overlay_instances: [],
    intelligence: {
      structure: "Confirmed historical observations.",
      momentum: "Independent momentum evidence.",
      agreement: "No combined probability.",
      volume: "Preceding completed baseline.",
      volatility: "Historical volatility.",
      deviation: "Historical deviation.",
      contradictions: [],
      limitations: ["Synthetic fixture; no provider calls."],
    },
    calculation_identity: JSON.stringify(
      request.configuration.indicators.map((item) => item.parameters),
    ),
    research_snapshot_id: request.research_snapshot_id || null,
    numerical_cache_hits: 1,
    dependency_calculations: 1,
    warnings: [],
  };
}
