import type { Timeframe } from "@/lib/terminal/types";

export type ResearchNumber = string | number | null;
export type ResearchReference = {
  candle_id: string;
  timestamp: string;
  available_at: string;
  timeframe: string;
};
export type ResearchEvidence = {
  id: string;
  kind: "observable" | "calculated" | "pattern" | "contradiction";
  name: string;
  message: string;
  available_at: string;
  references: ResearchReference[];
  values: Record<string, ResearchNumber>;
};
export type ResearchSwing = {
  id: string;
  kind: "high" | "low";
  price: string;
  occurred_at: string;
  available_at: string;
  confirmed_at: string | null;
  invalidated_at: string | null;
  status: "provisional" | "confirmed" | "invalidated";
  relation: string;
  candle: ResearchReference;
  indicators: Record<string, ResearchNumber>;
};
export type ResearchPattern = {
  id: string;
  kind: string;
  oscillator: string | null;
  timeframe: string;
  pivots: ResearchSwing[];
  first_observable_at: string;
  confirmed_at: string | null;
  invalidated_at: string | null;
  expires_at: string;
  status: "provisional" | "confirmed" | "invalidated" | "expired";
  level: string;
  tolerance: string;
  evidence_ids: string[];
  measurements: Record<string, ResearchNumber>;
};
export type ResearchHypothesis = {
  id: string;
  classification: string;
  status: "unconfirmed";
  explanations: string[];
  supporting_evidence_ids: string[];
  contradictory_evidence_ids: string[];
  probability: null;
};
export type ResearchMomentum = {
  period: number | null;
  parameters: Record<string, number>;
  timestamp: string | null;
  values: Record<string, ResearchNumber>;
  conditions: string[];
};
export type ResearchFrame = {
  timeframe: string;
  quality: {
    status: "READY" | "INSUFFICIENT_DATA" | "GAPPED" | "STALE" | "CONFLICTED";
    expected_candles: number;
    available_candles: number;
    missing_candles: number;
    duplicate_candles: number;
    conflict_ids: string[];
    invalid_candle_ids: string[];
    last_closed_candle: string | null;
    expected_last_closed_candle: string;
    missing_timestamps: string[];
  };
  trend: string;
  volatility: string;
  momentum_condition: string;
  atr: ResearchNumber;
  reference_close: ResearchNumber;
  structure: {
    label: string;
    swings: ResearchSwing[];
    range_high: ResearchNumber;
    range_low: ResearchNumber;
    transition: string | null;
  };
  rsi: ResearchMomentum;
  macd: ResearchMomentum;
  ppo: ResearchMomentum;
  volume: {
    window: number;
    total_volume: ResearchNumber;
    rolling_average: ResearchNumber;
    relative_volume: ResearchNumber;
    z_score: ResearchNumber;
    condition: string;
    taker_buy_volume: ResearchNumber;
    trade_side_proxy_available: boolean;
  };
  deviations: {
    price_z_scores: Record<string, ResearchNumber>;
    moving_average_deviation_pct: Record<string, ResearchNumber>;
    reference_mean: ResearchNumber;
    atr_normalized_deviation: ResearchNumber;
    deviation_condition: string;
    bollinger_middle: ResearchNumber;
    bollinger_upper: ResearchNumber;
    bollinger_lower: ResearchNumber;
    bollinger_bandwidth: ResearchNumber;
    bollinger_percent_b: ResearchNumber;
  };
  patterns: ResearchPattern[];
  hypotheses: ResearchHypothesis[];
  evidence: ResearchEvidence[];
  warnings: string[];
};
export type ResearchSnapshot = {
  id: string;
  analysis_run_id: string | null;
  created_at: string;
  snapshot: {
    workspace_id: string;
    symbol_id: string;
    source_id: string;
    symbol: string;
    native_indicator_evidence?:
      import("@/lib/indicator-studio/types").NativeObservationEvidence | null;
    observation_at: string;
    higher_timeframe: Timeframe;
    lower_timeframe: Timeframe;
    higher: ResearchFrame;
    lower: ResearchFrame;
    supporting_evidence: ResearchEvidence[];
    contradictory_evidence: ResearchEvidence[];
    hypotheses: ResearchHypothesis[];
    warnings: string[];
    engine_version: string;
    configuration_version: string;
    input_hash: string;
    configuration: Record<string, unknown>;
  };
};

export type ResearchOutcome = {
  evaluation_version?: string;
  id: string;
  snapshot_id: string;
  horizon_candles: number;
  evaluated_at: string;
  result: {
    reference_close: string;
    final_close: string;
    highest_high: string;
    lowest_low: string;
    close_change_pct: string;
    observations: {
      pattern_id: string;
      status_at_observation?: ResearchPattern["status"];
      label: string;
      level: string;
      tolerance: string;
    }[];
    excluded_pattern_ids?: string[];
    probability: null;
    interpretation: string;
  };
};
