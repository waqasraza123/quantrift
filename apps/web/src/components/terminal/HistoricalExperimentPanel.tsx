"use client";

import type { TerminalWorkspaceState } from "./useTerminalWorkspace";
import { useHistoricalExperiments } from "./useHistoricalExperiments";
import { HistoricalExperimentForm } from "./HistoricalExperimentForm";
import { HistoricalExperimentResults } from "./HistoricalExperimentResults";
import { HistoricalExperimentCases } from "./HistoricalExperimentCases";
import {
  researchLabel,
  researchTimestamp,
} from "@/lib/market-research/presentation";

export function HistoricalExperimentPanel({
  state,
}: {
  state: TerminalWorkspaceState;
}) {
  const controller = useHistoricalExperiments(state);
  const { selected, availability, runs, busy, control } = controller;
  return (
    <div className="qt-intelligence">
      <div className="qt-section-label">
        HISTORICAL RESEARCH EXPERIMENTS<span>Deterministic evidence</span>
      </div>
      <p>
        Historical frequencies, descriptive uncertainty, and separately measured
        outcomes. No live trade selection, order instructions, or AI-generated
        statistics.
      </p>
      {controller.message && (
        <p role="alert" className="qt-notice">
          {controller.message}
        </p>
      )}
      {!availability && !controller.message && (
        <p role="status">Loading historical research availability…</p>
      )}
      {availability && !availability.enabled && (
        <p>
          Historical experiments are disabled. Previously stored results remain
          available through the research APIs.
        </p>
      )}
      {availability?.enabled && (
        <HistoricalExperimentForm state={state} controller={controller} />
      )}
      {runs.length > 0 && (
        <label>
          Saved historical experiments
          <select
            value={selected?.id || ""}
            onChange={(event) => {
              const run = runs.find((item) => item.id === event.target.value);
              if (run) controller.select(run);
            }}
          >
            <option value="">Select experiment</option>
            {runs.map((run) => (
              <option key={run.id} value={run.id}>
                {run.name} · {researchLabel(run.status)}
              </option>
            ))}
          </select>
        </label>
      )}
      {selected && (
        <section>
          <h3>
            {selected.name} · {researchLabel(selected.status)}
          </h3>
          <p role="status">
            {selected.progress.processed_observations}/
            {selected.progress.expected_observations} observations processed ·
            remaining{" "}
            {Math.max(
              0,
              selected.progress.expected_observations -
                selected.progress.processed_observations,
            )}{" "}
            · {researchLabel(selected.progress.phase)}
          </p>
          <progress
            max={selected.progress.expected_observations || 1}
            value={selected.progress.processed_observations}
            aria-label="Historical replay progress"
          />
          <p>
            Data-quality exclusions {selected.progress.quality_excluded} ·
            missing outcomes {selected.progress.missing_outcomes} ·
            partition-crossing exclusions{" "}
            {selected.progress.partition_excluded_outcomes} · eligible outcomes{" "}
            {selected.progress.eligible_outcomes}
          </p>
          <p>
            Created {researchTimestamp(selected.created_at)} · started{" "}
            {researchTimestamp(selected.progress.started_at)} · completed{" "}
            {researchTimestamp(selected.progress.completed_at)}
          </p>
          {selected.error_message && (
            <p role="alert">{selected.error_message}</p>
          )}
          {["queued", "running"].includes(selected.status) && (
            <button disabled={busy} onClick={() => void control("cancel")}>
              Cancel historical experiment
            </button>
          )}
          {selected.status === "failed" && availability?.enabled && (
            <button disabled={busy} onClick={() => void control("retry")}>
              Retry from durable checkpoint
            </button>
          )}
          <details>
            <summary>Immutable dataset, configuration, and versions</summary>
            <pre>{JSON.stringify(selected.manifest, null, 2)}</pre>
          </details>
          {!selected.results && (
            <p>
              Completed statistical results are unavailable. Partial replay
              records are shown only as progress and audit evidence.
            </p>
          )}
          {selected.results && (
            <HistoricalExperimentResults
              key={selected.id}
              results={selected.results}
            />
          )}
          <HistoricalExperimentCases
            key={selected.id}
            run={selected}
            theme={state.preferences.theme}
          />
        </section>
      )}
    </div>
  );
}
