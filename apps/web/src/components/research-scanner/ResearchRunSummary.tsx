"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { unwrap } from "@/lib/terminal/api";
import * as api from "@/lib/research-scanner/api";
import { categoryLabel, type ResearchRun } from "@/lib/research-scanner/types";

export function ResearchRunSummary({
  run,
  workspaceId,
  scope,
}: {
  run: ResearchRun;
  workspaceId: string;
  scope: string;
}) {
  const coverage = run.coverage_json;
  return (
    <>
      <dl className="qr-research-metrics">
        <div>
          <dt>Status</dt>
          <dd>{run.status}</dd>
        </div>
        <div>
          <dt>Historical cutoff</dt>
          <dd>{run.observation_at}</dd>
        </div>
        <div>
          <dt>Datasets examined</dt>
          <dd>
            {coverage.examined || 0} / {run.dataset_count}
          </dd>
        </div>
        <div>
          <dt>Historical markets examined</dt>
          <dd>{coverage.markets_examined || 0}</dd>
        </div>
        <div>
          <dt>Checkpoint progress</dt>
          <dd>
            {run.cursor} / {run.dataset_count}
          </dd>
        </div>
        <div>
          <dt>New historical observations</dt>
          <dd>{run.digest_json.observation_count ?? "Pending"}</dd>
        </div>
        <div>
          <dt>Processing duration</dt>
          <dd>
            {run.completed_at
              ? (run.digest_json.duration_seconds?.toFixed(2) ?? "Unavailable")
              : "Pending"}{" "}
            s
          </dd>
        </div>
      </dl>
      {coverage.truncated && (
        <p>
          Universe was bounded by the configured dataset limit. Coverage is
          partial.
        </p>
      )}
      <details>
        <summary>Coverage, skipped datasets & data quality</summary>
        <pre>{JSON.stringify(coverage, null, 2)}</pre>
      </details>
      <details open>
        <summary>Historical event distribution</summary>
        {Object.entries(run.digest_json.distribution || {}).map(
          ([category, count]) => (
            <p key={category}>
              {categoryLabel(category)}: {count}
            </p>
          ),
        )}
        {["completed", "partial"].includes(run.status) &&
          run.digest_json.observation_count === 0 && (
            <p>
              No new descriptive observations were included in this research
              digest.
            </p>
          )}
      </details>
      {Object.entries(run.digest_json.categories || {}).map(
        ([category, items]) => (
          <details key={category}>
            <summary>{categoryLabel(category)}</summary>
            {items.map((item) => (
              <article key={item.id}>
                <h3>
                  {item.symbol} · {item.timeframe}
                </h3>
                <p>{item.explanation}</p>
                <p>
                  Contradictions:{" "}
                  {item.contradictory_evidence.join(" ") ||
                    "None recorded; absence does not establish certainty."}
                </p>
                <Link href={item.url}>Inspect historical evidence</Link>
              </article>
            ))}
          </details>
        ),
      )}
      <ResearchFrameRecords
        key={run.id}
        workspaceId={workspaceId}
        runId={run.id}
        scope={scope}
      />
      {run.digest_json.limitations?.map((limitation) => (
        <p key={limitation}>{limitation}</p>
      ))}
    </>
  );
}

function ResearchFrameRecords({
  workspaceId,
  runId,
  scope,
}: {
  workspaceId: string;
  runId: string;
  scope: string;
}) {
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const rows = useQuery({
    queryKey: ["research", scope, "frame-records", runId, offset],
    enabled: open,
    queryFn: async ({ signal }) =>
      unwrap(
        await api.researchFrameRecords(workspaceId, runId, offset, signal),
      ),
    retry: false,
  });
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Inspect recorded native timeframe measurements</summary>
      {rows.isFetching && (
        <p role="status">Loading stored historical input windows…</p>
      )}
      {rows.error && <p role="alert">{rows.error.message}</p>}
      {rows.data?.map((frame) => (
        <details
          key={`${frame.dataset.source_id}:${frame.dataset.symbol_id}:${frame.dataset.timeframe}`}
        >
          <summary>
            {frame.dataset.symbol} · {frame.dataset.timeframe} ·{" "}
            {frame.quality.status}
          </summary>
          <p>
            Historical cutoff: {frame.dataset.observation_at}; last eligible
            candle open: {frame.quality.last_closed_candle || "Unavailable"}.
          </p>
          <p>Dataset revision: {frame.dataset.fingerprint}</p>
          {frame.indicators.map((indicator) => (
            <div key={indicator.instance_id}>
              <strong>
                {categoryLabel(indicator.indicator_id)} · {indicator.status}
              </strong>
              <p>
                {indicator.readings
                  .map(
                    (reading) =>
                      `${reading.output_id}: ${reading.value ?? "Unavailable"}`,
                  )
                  .join(" · ")}
              </p>
              <p>
                {indicator.calculation_version} ·{" "}
                {JSON.stringify(indicator.parameters)}
              </p>
            </div>
          ))}
        </details>
      ))}
      <div className="qr-research-actions">
        <button
          type="button"
          disabled={!offset}
          onClick={() => setOffset(Math.max(0, offset - 10))}
        >
          Previous timeframe records
        </button>
        <button
          type="button"
          disabled={rows.data?.length !== 10}
          onClick={() => setOffset(offset + 10)}
        >
          Next timeframe records
        </button>
      </div>
    </details>
  );
}
