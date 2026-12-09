"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api/client";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import { restoreResearchConfiguration } from "@/lib/indicator-studio/restore";
import { unwrap } from "@/lib/terminal/api";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function NativeSavedObservations({
  state,
}: {
  state: TerminalWorkspaceState;
}) {
  const [page, setPage] = useState(0);
  const cutoff = state.params.get("nativeObservation");
  const snapshots = useQuery({
    queryKey: [
      "native-saved-observations",
      state.scope,
      state.selectedSymbol?.id,
      state.source?.id,
      cutoff,
      page,
      state.researchSnapshot?.id,
    ],
    enabled:
      !!state.workspace && !!state.selectedSymbol && !!state.source && !!cutoff,
    queryFn: async ({ signal }) =>
      unwrap(
        await apiGet<ResearchSnapshot[]>("/market-research/snapshots", {
          signal,
          query: {
            workspace_id: state.workspace!.id,
            symbol_id: state.selectedSymbol!.id,
            source_id: state.source!.id,
            observation_at_lte: cutoff!,
            native_only: true,
            limit: 5,
            offset: page * 5,
          },
        }),
      ),
    retry: false,
  });
  return (
    <section aria-label="Saved native observations">
      <h3>Saved historical observations</h3>
      <p>
        Immutable research settings and input revisions. Your current appearance
        preferences remain editable. Later observations are excluded by the
        server cutoff.
      </p>
      {snapshots.error && <p role="alert">{snapshots.error.message}</p>}
      {snapshots.isFetching && (
        <p role="status">Loading saved historical research…</p>
      )}
      {snapshots.data?.map((record) => (
        <article className="qt-research-note" key={record.id}>
          <div>
            <strong>
              {record.snapshot.symbol} · {record.snapshot.observation_at}
            </strong>
            <p>
              {record.snapshot.native_indicator_evidence?.indicators.length}{" "}
              native indicator instances ·{" "}
              {record.snapshot.native_indicator_evidence?.version}
            </p>
          </div>
          <button
            type="button"
            disabled={state.nativeStudio.saving}
            onClick={() => {
              const evidence = record.snapshot.native_indicator_evidence;
              const complete = state.nativeStudio.templates.find(
                (item) => item.id === "complete_intelligence",
              )?.configuration;
              if (
                !evidence ||
                !complete ||
                typeof evidence.configuration.timeframe !== "string"
              )
                return;
              try {
                state.nativeStudio.modify((current) =>
                  restoreResearchConfiguration(current, evidence, complete),
                );
                state.setResearchSnapshot(record);
                state.navigate({
                  symbolId: record.snapshot.symbol_id,
                  sourceId: record.snapshot.source_id,
                  timeframe: evidence.configuration.timeframe,
                  nativeObservation: record.snapshot.observation_at,
                  endTime: null,
                  signalId: null,
                  analysisRunId: null,
                });
                state.update({ analystOpen: true });
              } catch (error) {
                state.nativeStudio.setError(
                  error instanceof Error
                    ? error.message
                    : "Unable to restore the saved research configuration.",
                );
              }
            }}
          >
            Restore research settings & observation
          </button>
        </article>
      ))}
      {!snapshots.isFetching && !snapshots.data?.length && (
        <p>No saved native observations in this eligible page.</p>
      )}
      <button
        type="button"
        disabled={!page || snapshots.isFetching}
        onClick={() => setPage((value) => value - 1)}
      >
        Previous observations page
      </button>
      <button
        type="button"
        disabled={snapshots.data?.length !== 5 || snapshots.isFetching}
        onClick={() => setPage((value) => value + 1)}
      >
        Older observations
      </button>
    </section>
  );
}
