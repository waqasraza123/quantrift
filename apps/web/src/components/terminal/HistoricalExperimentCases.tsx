"use client";

import { useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";
import {
  researchBase,
  type HistoricalExperiment,
  type ObservationPage,
  type HistoricalCaseCharts as Charts,
  type HistoricalCaseResult,
  type SelectedHistoricalCase,
  type ExperimentObservation,
} from "@/lib/historical-research/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import {
  researchTimestamp,
  researchLabel,
} from "@/lib/market-research/presentation";
import { AiResearchPanel } from "./AiResearchPanel";
import { HistoricalCaseCharts } from "./HistoricalCaseCharts";
import { ResearchFramePanel } from "./ResearchFramePanel";
import { ResearchEvidenceList } from "./ResearchEvidenceList";

export function HistoricalExperimentCases({
  run,
  theme,
}: {
  run: HistoricalExperiment;
  theme: "dark" | "light";
}) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<ObservationPage | null>(null);
  const [selected, setSelected] = useState<SelectedHistoricalCase | null>(null);
  const [cases, setCases] = useState<HistoricalCaseResult | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setMessage("");
    setPage(null);
    void apiGet<ObservationPage>(
      `${researchBase}/runs/${run.id}/observations`,
      {
        signal: controller.signal,
        query: { workspace_id: run.workspace_id, offset, limit: 25 },
      },
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) setPage(result.data);
      else setMessage(result.error.message);
    });
    return () => controller.abort();
  }, [run.id, run.workspace_id, offset, run.status]);
  useEffect(() => () => request.current?.abort(), [run.id]);
  const inspect = async (
    observation: ExperimentObservation,
    horizon: number,
  ) => {
    if (!observation.snapshot_id) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setMessage("");
    setSelected(null);
    setCases(null);
    const [snapshot, charts] = await Promise.all([
      apiGet<ResearchSnapshot>(
        `/market-research/snapshots/${observation.snapshot_id}`,
        {
          signal: controller.signal,
          query: { workspace_id: run.workspace_id },
        },
      ),
      apiGet<Charts>(
        `${researchBase}/runs/${run.id}/observations/${observation.id}/charts`,
        {
          signal: controller.signal,
          query: { workspace_id: run.workspace_id, horizon_minutes: horizon },
          timeoutMs: 30000,
        },
      ),
    ]);
    if (controller.signal.aborted || request.current !== controller) return;
    setBusy(false);
    if (!snapshot.ok) setMessage(snapshot.error.message);
    else if (!charts.ok) setMessage(charts.error.message);
    else
      setSelected({
        observation,
        snapshot: snapshot.data,
        charts: charts.data,
      });
  };
  const findCases = async () => {
    if (!selected) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setMessage("");
    const result = await apiPost<HistoricalCaseResult>(
      `${researchBase}/runs/${run.id}/cases`,
      { snapshot_id: selected.snapshot.id, limit: 10 },
      { signal: controller.signal, query: { workspace_id: run.workspace_id } },
    );
    if (controller.signal.aborted || request.current !== controller) return;
    setBusy(false);
    if (result.ok) setCases(result.data);
    else setMessage(result.error.message);
  };
  const exportPage = async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setMessage("");
    const result = await apiGet<unknown>(
      `${researchBase}/runs/${run.id}/export`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: run.workspace_id, offset, limit: 25 },
      },
    );
    if (controller.signal.aborted || request.current !== controller) return;
    setBusy(false);
    if (!result.ok) {
      setMessage(result.error.message);
      return;
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(result.data, null, 2)], {
        type: "application/json",
      }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `quantrift-research-${run.id}-${offset}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  };
  return (
    <section aria-label="Historical experiment observations">
      <h3>Traceable historical observations</h3>
      {message && <p role="alert">{message}</p>}
      {busy && <p role="status">Loading historical evidence…</p>}
      {!page && !message && <p>Loading observation references…</p>}
      {page?.observations.map((observation) => (
        <article key={observation.id} className="qt-research-result">
          <strong>
            {String(observation.features.symbol || observation.symbol_id)} ·{" "}
            {researchTimestamp(observation.observation_at)}
          </strong>
          {observation.exclusion_reason && (
            <p>Excluded: {researchLabel(observation.exclusion_reason)}</p>
          )}
          <div>
            {observation.outcomes.map((outcome) => (
              <button
                key={outcome.horizon_minutes}
                disabled={busy || !observation.snapshot_id}
                onClick={() =>
                  void inspect(observation, outcome.horizon_minutes)
                }
              >
                {outcome.horizon_minutes} min · {researchLabel(outcome.status)}
              </button>
            ))}
          </div>
        </article>
      ))}
      <button
        disabled={offset === 0}
        onClick={() => setOffset(Math.max(0, offset - 25))}
      >
        Previous observations
      </button>
      <button
        disabled={page?.next_offset === null || !page}
        onClick={() => {
          if (page?.next_offset !== null && page?.next_offset !== undefined)
            setOffset(page.next_offset);
        }}
      >
        Next observations
      </button>
      {["completed", "completed_with_warnings"].includes(run.status) && (
        <button disabled={busy} onClick={() => void exportPage()}>
          Export results and this observation page
        </button>
      )}
      {selected && (
        <section>
          <h3>
            Immutable snapshot ·{" "}
            {researchTimestamp(selected.snapshot.snapshot.observation_at)}
          </h3>
          <p>
            {selected.snapshot.snapshot.engine_version} ·{" "}
            {selected.snapshot.snapshot.configuration_version}
          </p>
          <HistoricalCaseCharts
            charts={selected.charts}
            snapshot={selected.snapshot}
            theme={theme}
          />
          <details>
            <summary>Original multi-timeframe evidence and hypotheses</summary>
            <ResearchFramePanel
              frame={selected.snapshot.snapshot.higher}
              title="Original higher-timeframe context"
              selected=""
            />
            <ResearchFramePanel
              frame={selected.snapshot.snapshot.lower}
              title="Original lower-timeframe observations"
              selected=""
            />
            <ResearchEvidenceList
              title="Original supporting evidence"
              items={selected.snapshot.snapshot.supporting_evidence}
            />
            <ResearchEvidenceList
              title="Original contradictory evidence"
              items={selected.snapshot.snapshot.contradictory_evidence}
            />
            <pre>
              {JSON.stringify(selected.snapshot.snapshot.hypotheses, null, 2)}
            </pre>
          </details>
          <AiResearchPanel
            key={selected.snapshot.id}
            snapshot={selected.snapshot}
            experimentId={run.id}
          />
          <button
            disabled={
              busy ||
              !["completed", "completed_with_warnings"].includes(run.status)
            }
            onClick={() => void findCases()}
          >
            Find prior comparable examples
          </button>
        </section>
      )}
      {cases && (
        <section>
          <h3>Prior historical examples · feature similarity only</h3>
          <p>{cases.warnings.join(" ")}</p>
          {cases.cases.map((example) => (
            <details key={example.observation_id}>
              <summary>
                {example.symbol} · {researchTimestamp(example.observation_at)} ·
                similarity {example.similarity}
              </summary>
              <p>{example.matched_reasons.join("; ")}</p>
              <p>{example.differing_reasons.join("; ")}</p>
              <pre>
                {JSON.stringify(
                  {
                    features: example.features,
                    separately_recorded_outcomes: example.subsequent_outcomes,
                  },
                  null,
                  2,
                )}
              </pre>
            </details>
          ))}
        </section>
      )}
    </section>
  );
}
