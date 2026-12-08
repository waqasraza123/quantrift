"use client";

import { useState } from "react";
import type {
  Frequency,
  ResearchResults,
} from "@/lib/historical-research/types";
import {
  researchLabel as label,
  researchNumber as number,
} from "@/lib/market-research/presentation";

function percentage(value: string | null): string {
  return value === null ? "Unavailable" : `${number(Number(value) * 100)}%`;
}
export function HistoricalFrequency({ value }: { value: Frequency }) {
  return (
    <span>
      {percentage(value.frequency)} · {value.successes}/{value.denominator} ·{" "}
      {value.interval.lower !== null && value.interval.upper !== null
        ? `${percentage(value.interval.level)} nominal Wilson interval: ${percentage(value.interval.lower)}–${percentage(value.interval.upper)}`
        : `Interval unavailable (${label(value.interval.status)})`}
      {value.evidence_status === "INSUFFICIENT_EVIDENCE" &&
        " · insufficient evidence"}
    </span>
  );
}

export function HistoricalExperimentResults({
  results,
}: {
  results: ResearchResults;
}) {
  const [page, setPage] = useState(0);
  const [baselinePage, setBaselinePage] = useState(0);
  const groups = results.cohorts.slice(page * 10, (page + 1) * 10);
  return (
    <section aria-label="Historical statistical results">
      <h3>Historical descriptive statistics</h3>
      <p>
        Frequencies describe this recorded sample. They are not guaranteed
        future probabilities or deterministic confidence scores.
      </p>
      <ul>
        {results.warnings.map((warning) => (
          <li key={warning}>{warning}</li>
        ))}
      </ul>
      <details>
        <summary>All observations, exclusions, and missing horizons</summary>
        <pre>{JSON.stringify(results.populations, null, 2)}</pre>
      </details>
      {groups.length === 0 && (
        <p>
          No selected cohort has eligible observations. Review exclusions and
          missing history; missing statistics are unavailable.
        </p>
      )}
      {groups.map((cohort, index) => (
        <article key={`${page}:${index}`} className="qt-research-result">
          <h4>
            {Object.entries(cohort.dimensions)
              .map(([key, value]) => `${label(key)}: ${label(value)}`)
              .join(" · ")}{" "}
            · {cohort.horizon_minutes} min
          </h4>
          <p>
            <strong>{label(cohort.sample_quality)}</strong> ·{" "}
            {label(cohort.evidence_status)}
          </p>
          <p>
            Raw {cohort.raw_observation_count} · deduplicated{" "}
            {cohort.deduplicated_observation_count} · sampled{" "}
            {cohort.selected_sample_count} · eligible outcomes{" "}
            {cohort.eligible_outcome_count} · missing{" "}
            {cohort.missing_outcome_count} · excluded{" "}
            {cohort.excluded_observation_count}
          </p>
          <p>
            {cohort.duplicate_count} duplicate detections ·{" "}
            {cohort.overlap_count} overlapping windows · retained overlap:{" "}
            {cohort.retained_overlapping_observations ? "yes" : "no"}
          </p>
          <dl>
            {Object.entries(cohort.frequencies).map(([name, frequency]) => (
              <div key={name}>
                <dt>{label(name)}</dt>
                <dd>
                  <HistoricalFrequency value={frequency} />
                </dd>
              </div>
            ))}
          </dl>
          <p>
            Return mean {number(cohort.returns.mean)}% · median{" "}
            {number(cohort.returns.median)}% · sample SD{" "}
            {number(cohort.returns.sample_standard_deviation)} · IQR{" "}
            {number(cohort.returns.interquartile_range)}
          </p>
          <p>
            Observed return range {number(cohort.returns.minimum)}% to{" "}
            {number(cohort.returns.maximum)}%.
          </p>
          <details>
            <summary>Return percentiles and movement distributions</summary>
            <pre>
              {JSON.stringify(
                {
                  percentiles: cohort.returns.percentiles,
                  measurements: cohort.measurements,
                },
                null,
                2,
              )}
            </pre>
          </details>
          <details>
            <summary>
              Chronological stability and partition denominators
            </summary>
            <p>
              Development, validation, and reserved evaluation remain
              chronological. Horizons crossing a partition boundary are
              excluded.
            </p>
            {cohort.partitions.map((partition) => (
              <p key={partition.partition}>
                {label(partition.partition)} ·{" "}
                {partition.eligible_outcome_count} eligible ·{" "}
                {partition.missing_outcome_count} missing ·{" "}
                {partition.excluded_observation_count} excluded ·{" "}
                {label(partition.evidence_status)}
              </p>
            ))}
            <pre>{JSON.stringify(cohort.temporal_stability, null, 2)}</pre>
          </details>
          <details>
            <summary>Concentration and exclusion reasons</summary>
            <pre>
              {JSON.stringify(
                {
                  symbols: cohort.symbol_concentration,
                  months: cohort.month_concentration,
                  reasons: cohort.exclusion_reasons,
                },
                null,
                2,
              )}
            </pre>
          </details>
        </article>
      ))}
      <div className="qt-intelligence-controls">
        <button disabled={page === 0} onClick={() => setPage(page - 1)}>
          Previous cohorts
        </button>
        <span>Cohort page {page + 1}</span>
        <button
          disabled={(page + 1) * 10 >= results.cohorts.length}
          onClick={() => setPage(page + 1)}
        >
          Next cohorts
        </button>
      </div>
      <h3>Compatible baseline comparisons</h3>
      <p>
        Controls are nonmatching observations from the same symbol/source,
        timeframes, configuration, trend, volatility, and chronological
        partition. Percentage-point differences are descriptive comparisons.
      </p>
      {!results.baseline_comparisons.length && (
        <p>No compatible nonmatching baseline is available.</p>
      )}
      {results.baseline_comparisons
        .slice(baselinePage * 10, (baselinePage + 1) * 10)
        .map((comparison, index) => (
          <details key={`${baselinePage}:${index}`}>
            <summary>
              {Object.values(comparison.dimensions).join(" · ")} ·{" "}
              {comparison.horizon_minutes} min · cohort n=
              {comparison.cohort_sample_size}, baseline n=
              {comparison.baseline_sample_size} ·{" "}
              {label(comparison.comparability)}
            </summary>
            <p>{comparison.warnings.join(" ")}</p>
            <pre>
              {JSON.stringify(comparison.compatible_population, null, 2)}
            </pre>
            {Object.entries(comparison.frequencies).map(([measure, values]) => (
              <div key={measure}>
                <h4>{label(measure)}</h4>
                <p>
                  Cohort: <HistoricalFrequency value={values.cohort} />
                </p>
                <p>
                  Baseline: <HistoricalFrequency value={values.baseline} />
                </p>
                <p>
                  Difference: {number(values.difference_percentage_points)}{" "}
                  percentage points
                </p>
              </div>
            ))}
          </details>
        ))}
      <button
        disabled={baselinePage === 0}
        onClick={() => setBaselinePage(baselinePage - 1)}
      >
        Previous baselines
      </button>
      <button
        disabled={
          (baselinePage + 1) * 10 >= results.baseline_comparisons.length
        }
        onClick={() => setBaselinePage(baselinePage + 1)}
      >
        Next baselines
      </button>
      <details>
        <summary>Regime, weekday, and versioned session comparisons</summary>
        <p>
          Session labels are descriptive time categories, not evidence of
          participant geography.
        </p>
        <pre>{JSON.stringify(results.regime_comparisons, null, 2)}</pre>
      </details>
    </section>
  );
}
