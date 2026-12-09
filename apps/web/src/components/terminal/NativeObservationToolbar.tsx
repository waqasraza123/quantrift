"use client";

import { useEffect, useState } from "react";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";
import {
  researchObservationInput,
  researchUtcTimestamp,
} from "@/lib/market-research/presentation";
import { timeframeToMilliseconds } from "@/lib/charts/candles";

export function NativeObservationToolbar({
  state,
}: {
  state: TerminalWorkspaceState;
}) {
  const selected = state.params.get("nativeObservation");
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const timestamp =
      selected ||
      (state.latest
        ? new Date(
            Date.parse(state.latest.timestamp) +
              (timeframeToMilliseconds(state.timeframe) || 0),
          ).toISOString()
        : "");
    setValue(
      timestamp && Number.isFinite(Date.parse(timestamp))
        ? researchObservationInput(timestamp)
        : "",
    );
  }, [selected, state.timeframe, state.selectedSymbol?.id]);
  const select = (timestamp: string) => {
    let parsed: number;
    try {
      parsed = Date.parse(
        researchUtcTimestamp(
          timestamp.endsWith("Z")
            ? researchObservationInput(timestamp)
            : timestamp,
        ),
      );
    } catch {
      setError("Choose a valid historical UTC observation.");
      return;
    }
    if (!Number.isFinite(parsed) || parsed > Date.now()) {
      setError(
        "Choose a valid historical UTC observation at or before the present time.",
      );
      return;
    }
    setError("");
    state.navigate({
      workspaceId: state.workspace?.id || null,
      symbolId: state.selectedSymbol?.id || null,
      sourceId: state.source?.id || null,
      timeframe: state.timeframe,
      nativeObservation: new Date(parsed).toISOString(),
      endTime: null,
      signalId: null,
      analysisRunId: null,
    });
    state.update({ analystOpen: true });
  };
  if (!state.nativeStudio.enabled) return null;
  return (
    <div className="qt-native-observation">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          select(value);
        }}
      >
        <label>
          Historical observation (UTC)
          <input
            type="datetime-local"
            step={0.001}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            required
          />
        </label>
        <button type="submit">Inspect as of</button>
      </form>
      {state.nativeStudio.configuration?.historical_context && (
        <button
          type="button"
          onClick={() => {
            const saved = state.nativeStudio.configuration?.historical_context;
            if (!saved || saved.workspace_id !== state.workspace?.id) return;
            state.navigate({
              symbolId: saved.symbol_id,
              sourceId: saved.source_id,
              timeframe: saved.timeframe,
              nativeObservation: saved.observation_at,
              endTime: null,
              signalId: null,
              analysisRunId: null,
            });
          }}
        >
          Restore saved historical context
        </button>
      )}
      {state.nativeActive &&
        state.researchSnapshot?.snapshot.native_indicator_evidence && (
          <button
            type="button"
            onClick={() => {
              state.setResearchSnapshot(null);
              state.setNativeQuestion(null);
              state.setNativeEvidence("");
              state.nativeStudio.setError("");
            }}
          >
            Inspect current dataset revision at this cutoff
          </button>
        )}
      {state.nativeActive && (
        <>
          <button
            type="button"
            disabled={!value}
            onClick={() => {
              const duration = timeframeToMilliseconds(state.timeframe) || 0;
              select(
                new Date(Date.parse(`${value}Z`) - duration).toISOString(),
              );
            }}
          >
            Previous observation
          </button>
          <button
            type="button"
            disabled={
              !value ||
              Date.parse(`${value}Z`) +
                (timeframeToMilliseconds(state.timeframe) || 0) >
                Date.now()
            }
            onClick={() =>
              select(
                new Date(
                  Date.parse(`${value}Z`) +
                    (timeframeToMilliseconds(state.timeframe) || 0),
                ).toISOString(),
              )
            }
          >
            Next observation
          </button>
          <button
            type="button"
            onClick={() =>
              state.navigate({ nativeObservation: null, endTime: null })
            }
          >
            Exit historical Studio
          </button>
          <span>
            {state.nativeStudio.response?.dataset.exchange} ·{" "}
            {state.nativeStudio.response?.dataset.market} · as-of only
          </span>
        </>
      )}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
