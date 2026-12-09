export type Scalar = string | number | boolean | null;
export type NativeTimeframe = "1m" | "5m" | "15m" | "30m" | "1h" | "4h" | "1d";
export type PaneKind = "price" | "oscillator" | "volume";
export type ParameterSchema = {
  type?: string;
  title?: string;
  description?: string;
  default?: Scalar;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  enum?: Scalar[];
  anyOf?: ParameterSchema[];
  properties?: Record<string, ParameterSchema>;
  additionalProperties?: boolean;
};
export type IndicatorAppearance = {
  color: string;
  secondary_color: string;
  negative_color: string;
  line_width: number;
  line_style: "solid" | "dashed" | "dotted";
  opacity: string | number;
  shading: boolean;
  markers: boolean;
  labels: boolean;
};
export type IndicatorInstance = {
  id: string;
  indicator_id: string;
  calculation_version: "native_indicators_v1";
  parameters: Record<string, Scalar>;
  appearance: IndicatorAppearance;
  visible: boolean;
  pane_id: string;
};
export type StudioPane = {
  id: string;
  title: string;
  kind: PaneKind;
  height: number;
  collapsed: boolean;
};
export type ChartAppearance = {
  up_body: string;
  down_body: string;
  up_wick: string;
  down_wick: string;
  up_border: string;
  down_border: string;
  border_visible: boolean;
  price_scale: "linear" | "logarithmic" | "percentage";
  auto_scale: boolean;
  grid_visible: boolean;
};
export type StudioConfiguration = {
  version: "indicator_studio_v1";
  indicators: IndicatorInstance[];
  panes: StudioPane[];
  chart_type: "candles" | "bars" | "line" | "area";
  dashboard_mode: "compact" | "detailed";
  theme: "dark" | "light";
  chart: ChartAppearance;
  comparison_regime_instance_id: string | null;
  comparison_timeframes: NativeTimeframe[];
  history_candles: number;
  warmup_candles: number;
  historical_context: {
    workspace_id: string;
    symbol_id: string;
    source_id: string;
    timeframe: NativeTimeframe;
    observation_at: string;
  } | null;
  toolbar_visible: boolean;
  drawings_visible: boolean;
};
export type IndicatorDefinition = {
  id: string;
  name: string;
  description: string;
  category: string;
  calculation_version: "native_indicators_v1";
  parameter_schema: ParameterSchema;
  defaults: Record<string, Scalar>;
  inputs: string[];
  outputs: {
    id: string;
    name: string;
    visualization: "line" | "histogram" | "state";
    unit: string;
  }[];
  band_fill: [string, string] | null;
  compatible_panes: PaneKind[];
  default_pane: string;
  warmup_description: string;
  quality_requirements: string[];
  explanations: boolean;
  compatibility: string;
};
export type NativeReading = {
  output_id: string;
  value: string | null;
  previous_value: string | null;
};
export type IndicatorResult = {
  instance_id: string;
  indicator_id: string;
  calculation_version: string;
  calculation_identity: string;
  parameters: Record<string, Scalar>;
  status: "ready" | "warmup" | "missing_data";
  required_candles: number;
  available_candles: number;
  series: { output_id: string; values: (string | null)[] }[];
  readings: NativeReading[];
  explanation: string;
  evidence_id: string;
  warnings: string[];
};
export type NativeDataset = {
  workspace_id: string;
  symbol_id: string;
  source_id: string;
  symbol: string;
  exchange: string;
  market: string;
  timeframe: NativeTimeframe;
  observation_at: string;
  start_at: string | null;
  end_at: string | null;
  fingerprint: string;
  candle_count: number;
};
export type NativeCandle = {
  id: string;
  timestamp: string;
  available_at: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string | null;
};
export type NativeSwing = {
  id: string;
  kind: "high" | "low";
  price: string;
  occurred_at: string;
  confirmed_at: string | null;
  available_at: string;
  status: string;
  relation: string;
  tolerance: string;
};
export type NativePattern = {
  id: string;
  kind: string;
  oscillator: string | null;
  timeframe: string;
  level: string;
  side: "high" | "low";
  expires_at: string;
  first_observable_at: string;
  confirmed_at: string | null;
  invalidated_at: string | null;
  status: string;
  pivots: NativeSwing[];
  measurements: Record<string, Scalar>;
};
export type NativeZone = {
  id: string;
  anchor: string;
  lower: string;
  upper: string;
  score: string;
  high_tests: number;
  low_tests: number;
  distinct_tests: number;
  first_observation: string;
  most_recent_observation: string;
  available_at: string;
  observation_cutoff: string;
  pivot_ids: string[];
  explanation: string;
};
export type FrameQuality = {
  status: string;
  expected_candles: number;
  available_candles: number;
  missing_candles: number;
  duplicate_candles: number;
  last_closed_candle: string | null;
  expected_last_closed_candle: string;
  missing_timestamps: string[];
  conflict_ids: string[];
  invalid_candle_ids: string[];
};
export type NativeRegime = {
  calculation_version: string;
  parameters: Record<string, unknown>;
  timeframe: NativeTimeframe;
  observation_at: string;
  available_at: string | null;
  classification:
    | "uptrend"
    | "downtrend"
    | "sideways"
    | "transition"
    | "insufficient_history";
  explanation: string;
  values: NativeReading[];
  quality: FrameQuality;
};
export type NativeCalculation = {
  version: string;
  dataset: NativeDataset;
  comparison_datasets: NativeDataset[];
  quality: FrameQuality;
  candles: NativeCandle[];
  indicators: IndicatorResult[];
  regimes: NativeRegime[];
  zones: NativeZone[];
  swings: NativeSwing[];
  patterns: NativePattern[];
  overlay_instances: {
    instance_id: string;
    zones: NativeZone[];
    swings: NativeSwing[];
    patterns: NativePattern[];
  }[];
  intelligence: {
    structure: string;
    momentum: string;
    agreement: string;
    volume: string;
    volatility: string;
    deviation: string;
    contradictions: string[];
    limitations: string[];
  };
  research_snapshot_id: string | null;
  calculation_identity: string;
  numerical_cache_hits: number;
  dependency_calculations: number;
  warnings: string[];
};
export type NativeCalculationRequest = {
  workspace_id: string;
  symbol_id: string;
  source_id: string;
  timeframe: NativeTimeframe;
  observation_at: string;
  configuration: StudioConfiguration;
  candle_limit: number;
  warmup_candles: number;
  discovery_observation_id?: string | null;
  research_snapshot_id?: string | null;
  simulation_id?: string | null;
};
export type StudioProfile = {
  id: string;
  name: string;
  revision: number;
  configuration: StudioConfiguration;
  updated_at: string;
};
export type StudioAvailability = {
  enabled: boolean;
  version: string;
  can_persist: boolean;
  can_save_observation: boolean;
  limits: {
    history: number;
    instances: number;
    panes: number;
    drawings: number;
  };
};
export type StudioTemplate = {
  id: string;
  name: string;
  configuration: StudioConfiguration;
};
export type NativeDrawing = {
  id: string;
  symbol_id: string;
  source_id: string;
  timeframe: NativeTimeframe;
  observation_at: string;
  tool: "horizontal" | "trendline" | "rectangle" | "zone" | "ruler" | "text";
  points: { time: string; price: string }[];
  text: string;
  appearance: IndicatorAppearance;
  visible: boolean;
  locked: boolean;
  deleted: boolean;
  revision: number;
  created_at: string;
  updated_at: string;
  exchange: string;
  market: string;
};
export type NativeDrawingWrite = Omit<
  NativeDrawing,
  "revision" | "created_at" | "updated_at" | "exchange" | "market"
> & { expected_revision: number | null };
export const nativeAppearance: IndicatorAppearance = {
  color: "#70c8b9",
  secondary_color: "#d6af69",
  negative_color: "#e68079",
  line_width: 2,
  line_style: "solid",
  opacity: "1",
  shading: true,
  markers: true,
  labels: true,
};

export type NativeObservationEvidence = {
  version: "native_observation_v1";
  observation_at: string;
  calculation_identity: string;
  dataset_identity: string;
  configuration: Record<string, unknown>;
  datasets: (NativeDataset & { expected_candles: number })[];
  indicators: {
    instance_id: string;
    indicator_id: string;
    calculation_version: string;
    parameters: Record<string, Scalar>;
    status: string;
    readings: NativeReading[];
    explanation: string;
    definition: IndicatorDefinition;
  }[];
  regimes: NativeRegime[];
  zones: NativeZone[];
  swings: NativeSwing[];
  patterns: NativePattern[];
  limitations: string[];
};
