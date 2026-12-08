import type { Timeframe } from "@/lib/terminal/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";

export const researchBase = "/backtest-experiments/research";
export const patternChoices = [
  "regular_bullish_divergence",
  "regular_bearish_divergence",
  "hidden_bullish_divergence",
  "hidden_bearish_divergence",
  "equal_low_momentum_disagreement",
  "equal_high_momentum_disagreement",
  "double_bottom",
  "double_top",
  "structural_break_high",
  "structural_break_low",
  "failed_break_high",
  "failed_break_low",
] as const;
export type ResearchAvailability = {
  enabled: boolean;
  max_days: number;
  max_symbols: number;
  max_observations: number;
  max_cohorts: number;
  batch_size: number;
};
export type Frequency = {
  successes: number;
  denominator: number;
  not_applicable_count: number;
  frequency: string | null;
  evidence_status: string;
  interval: {
    lower: string | null;
    upper: string | null;
    level: string;
    status: string;
    method: string;
  };
};
export type Distribution = {
  count: number;
  mean: string | null;
  median: string | null;
  sample_standard_deviation: string | null;
  interquartile_range: string | null;
  minimum: string | null;
  maximum: string | null;
  percentiles: Record<string, string | null>;
  uncertainty: string;
};
export type ResearchStatistics = {
  raw_observation_count: number;
  selected_sample_count: number;
  eligible_outcome_count: number;
  missing_outcome_count: number;
  excluded_observation_count: number;
  exclusion_reasons: Record<string, number>;
  duplicate_count: number;
  overlap_count: number;
  deduplicated_observation_count: number;
  retained_overlapping_observations: boolean;
  sample_quality: string;
  evidence_status: string;
  returns: Distribution;
  measurements: Record<string, Distribution>;
  frequencies: Record<string, Frequency>;
  symbol_concentration: Record<string, number>;
  month_concentration: Record<string, number>;
};
export type ResearchCohort = ResearchStatistics & {
  dimensions: Record<string, string>;
  horizon_minutes: number;
  partitions: (ResearchStatistics & { partition: string })[];
  temporal_stability: Record<
    string,
    {
      compared_partitions: number;
      maximum_frequency_difference: string | null;
      material_change: boolean | null;
      status: string;
      warning: string;
    }
  >;
};
export type ResearchResults = {
  version: string;
  dataset_fingerprint: string;
  dataset_identity: string;
  cohorts: ResearchCohort[];
  populations: {
    horizon_minutes: number;
    total_observation_count: number;
    eligible_outcome_count: number;
    missing_outcome_count: number;
    excluded_observation_count: number;
    exclusion_reasons: Record<string, number>;
    raw_overlap_count: number;
  }[];
  baseline_comparisons: {
    dimensions: Record<string, string>;
    horizon_minutes: number;
    compatible_population: Record<string, string>;
    comparability: string;
    cohort_sample_size: number;
    baseline_sample_size: number;
    frequencies: Record<
      string,
      {
        cohort: Frequency;
        baseline: Frequency;
        difference_percentage_points: string | null;
      }
    >;
    warnings: string[];
  }[];
  regime_comparisons: (ResearchStatistics & {
    dimension: string;
    value: string;
    horizon_minutes: number;
  })[];
  warnings: string[];
};
export type HistoricalExperiment = {
  id: string;
  workspace_id: string;
  name: string;
  status: string;
  experiment_version: string;
  dataset_identity: string;
  manifest: {
    request: Record<string, unknown>;
    series: {
      symbol_id: string;
      source_id: string;
      symbol: string;
      exchange: string | null;
      market_type: string;
      source_type: string;
    }[];
    engine_version: string;
    statistics_version: string;
    outcome_version: string;
  };
  progress: {
    cursor: number;
    expected_observations: number;
    processed_observations: number;
    quality_excluded: number;
    eligible_outcomes: number;
    missing_outcomes: number;
    partition_excluded_outcomes: number;
    phase: string;
    job_id?: string;
    started_at: string | null;
    completed_at: string | null;
    dataset_fingerprint: string;
  };
  results: ResearchResults | null;
  error_message: string | null;
  created_at: string;
};
export type ExperimentObservation = {
  id: string;
  ordinal: number;
  snapshot_id: string | null;
  symbol_id: string;
  source_id: string;
  observation_at: string;
  features: Record<string, unknown>;
  exclusion_reason: string | null;
  outcomes: {
    horizon_minutes: number;
    status: string;
    reason: string | null;
    outcome_id: string | null;
    outcome_end_at: string;
  }[];
};
export type ObservationPage = {
  experiment_status: string;
  offset: number;
  limit: number;
  next_offset: number | null;
  observations: ExperimentObservation[];
};
export type HistoricalCaseResult = {
  query_snapshot_id: string;
  candidate_count: number;
  warnings: string[];
  cases: {
    observation_id: string;
    snapshot_id: string;
    symbol: string;
    observation_at: string;
    similarity: string;
    matched_reasons: string[];
    differing_reasons: string[];
    features: Record<string, unknown>;
    subsequent_outcomes: unknown[];
    quality: string;
  }[];
};
export type HistoricalChartCandle = {
  id: string;
  timestamp: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string | null;
  is_final: boolean;
};
export type HistoricalCaseCharts = {
  snapshot_id: string;
  observation_at: string;
  timeframe: Timeframe;
  original_candles: HistoricalChartCandle[];
  future_candles: HistoricalChartCandle[];
  outcome_end_at: string;
  outcome_status: string;
  future_warning: string | null;
  outcome: unknown;
  boundary: string;
};
export type SelectedHistoricalCase = {
  observation: ExperimentObservation;
  snapshot: ResearchSnapshot;
  charts: HistoricalCaseCharts;
};
