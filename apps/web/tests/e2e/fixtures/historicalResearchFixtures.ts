import type {
  Distribution,
  Frequency,
  HistoricalExperiment,
  ResearchCohort,
  ResearchResults,
  ResearchStatistics,
} from "../../../src/lib/historical-research/types";

export function researchStatisticsFixture(): ResearchStatistics {
  const frequency: Frequency = {
    successes: 6,
    denominator: 10,
    frequency: "0.6",
    not_applicable_count: 0,
    evidence_status: "INSUFFICIENT_EVIDENCE",
    interval: {
      lower: "0.3127",
      upper: "0.8318",
      level: "0.95",
      status: "nominal_independence_assumption",
      method: "wilson",
    },
  };
  const distribution: Distribution = {
    count: 10,
    mean: "0.2",
    median: "0.1",
    sample_standard_deviation: "1",
    interquartile_range: "1.5",
    minimum: "-2",
    maximum: "3",
    percentiles: {
      "5": "-1.5",
      "25": "-0.5",
      "50": "0.1",
      "75": "1",
      "95": "2.5",
    },
    uncertainty: "Descriptive dispersion only",
  };
  return {
    raw_observation_count: 40,
    selected_sample_count: 12,
    eligible_outcome_count: 10,
    missing_outcome_count: 2,
    excluded_observation_count: 28,
    exclusion_reasons: { duplicate_logical_event: 20, overlapping_horizon: 8 },
    duplicate_count: 20,
    overlap_count: 8,
    deduplicated_observation_count: 20,
    retained_overlapping_observations: false,
    sample_quality: "INSUFFICIENT_SAMPLE",
    evidence_status: "INSUFFICIENT_EVIDENCE",
    returns: distribution,
    measurements: { changePct: distribution },
    frequencies: {
      continuation: frequency,
      reversal: { ...frequency, successes: 4, frequency: "0.4" },
    },
    symbol_concentration: { ETHUSDT: 10 },
    month_concentration: { "2026-05": 10 },
  };
}
export function historicalResultsFixture(): ResearchResults {
  const statistics = researchStatisticsFixture();
  const cohort: ResearchCohort = {
    ...statistics,
    dimensions: { pattern_type: "double_bottom", trend: "UPTREND" },
    horizon_minutes: 15,
    partitions: ["development", "validation", "reserved_evaluation"].map(
      (partition) => ({ ...statistics, partition }),
    ),
    temporal_stability: {
      continuation: {
        compared_partitions: 0,
        maximum_frequency_difference: null,
        material_change: null,
        status: "INSUFFICIENT_EVIDENCE",
        warning: "Reserved observations never optimize settings.",
      },
    },
  };
  return {
    version: "research_statistics_v1",
    dataset_fingerprint: "fixture-fingerprint",
    dataset_identity: "fixture-dataset",
    cohorts: [cohort],
    populations: [
      {
        horizon_minutes: 15,
        total_observation_count: 40,
        eligible_outcome_count: 10,
        missing_outcome_count: 2,
        excluded_observation_count: 28,
        exclusion_reasons: {},
        raw_overlap_count: 8,
      },
    ],
    baseline_comparisons: [],
    regime_comparisons: [],
    warnings: [
      "Historical frequencies are not guaranteed future probabilities.",
      "Non-overlap does not establish independence.",
    ],
  };
}
export function historicalExperimentFixture(
  workspaceId: string,
  status = "running",
): HistoricalExperiment {
  const completed = status === "completed_with_warnings";
  return {
    id: "historical-experiment",
    workspace_id: workspaceId,
    name: "Fixture historical study",
    status,
    experiment_version: "research_experiment_v1",
    dataset_identity: "fixture-dataset",
    manifest: {
      request: {},
      series: [],
      engine_version: "market_research_v1",
      statistics_version: "research_statistics_v1",
      outcome_version: "research_outcomes_v2:fixture",
    },
    progress: {
      cursor: completed ? 40 : 5,
      expected_observations: 40,
      processed_observations: completed ? 40 : 5,
      quality_excluded: 0,
      eligible_outcomes: completed ? 10 : 0,
      missing_outcomes: completed ? 2 : 0,
      partition_excluded_outcomes: 0,
      phase: completed ? "completed" : "replay",
      started_at: "2026-05-05T00:00:00Z",
      completed_at: completed ? "2026-05-05T00:01:00Z" : null,
      dataset_fingerprint: "fixture-fingerprint",
    },
    results: completed ? historicalResultsFixture() : null,
    error_message: null,
    created_at: "2026-05-05T00:00:00Z",
  };
}
