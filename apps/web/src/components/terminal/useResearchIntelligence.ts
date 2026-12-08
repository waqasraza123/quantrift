"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import {
  researchObservationInput,
  researchUtcTimestamp,
} from "@/lib/market-research/presentation";
import type {
  ResearchOutcome,
  ResearchSnapshot,
} from "@/lib/market-research/types";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";
import { timeframes, type Timeframe } from "@/lib/terminal/types";

export function useResearchIntelligence(state: TerminalWorkspaceState) {
  const {
    workspace,
    selectedSymbol,
    source,
    timeframe,
    latest,
    selectedRun,
    researchSnapshot,
    setResearchSnapshot,
    selectedDrawing,
  } = state;
  const [configuration, setConfiguration] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [asOf, setAsOf] = useState("");
  const asOfEdited = useRef(false);
  const [higher, setHigher] = useState<Timeframe>("1h");
  const [lower, setLower] = useState<Timeframe>("5m");
  const [advanced, setAdvanced] = useState("");
  const [saved, setSaved] = useState<ResearchSnapshot[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [outcomes, setOutcomes] = useState<ResearchOutcome[]>([]);
  const [snapshotReadVersion, setSnapshotReadVersion] = useState(0);
  const [horizon, setHorizon] = useState(12);
  const [evaluationAt, setEvaluationAt] = useState("");
  const [showOverlays, setShowOverlays] = useState(
    state.researchOverlaysEnabled,
  );
  const contextKey = `${workspace?.id}:${selectedSymbol?.id}:${source?.id}`;
  const currentContext = useRef(contextKey);
  currentContext.current = contextKey;
  const activeRequest = useRef<AbortController | null>(null);
  const outcomeRequest = useRef<AbortController | null>(null);
  const currentSnapshotId = useRef<string | null>(researchSnapshot?.id || null);
  currentSnapshotId.current = researchSnapshot?.id || null;
  const mounted = useRef(true);
  const originalEnd = state.researchPreviousEnd;
  const cancelPendingRequests = useCallback(() => {
    activeRequest.current?.abort();
    activeRequest.current = null;
    outcomeRequest.current?.abort();
    outcomeRequest.current = null;
    setBusy(false);
  }, []);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    void apiGet<{ enabled: boolean; configuration: Record<string, unknown> }>(
      "/market-research/configuration",
      { optional: true, signal: controller.signal },
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (!result.ok) {
        setEnabled(false);
        setMessage(
          "Historical intelligence is not available from this server.",
        );
        return;
      }
      setEnabled(result.data.enabled);
      setConfiguration(result.data.configuration);
      const initial =
        researchSnapshot?.snapshot.configuration || result.data.configuration;
      setAdvanced(JSON.stringify(initial, null, 2));
      const high =
        researchSnapshot?.snapshot.higher_timeframe || initial.higher_timeframe;
      const low =
        researchSnapshot?.snapshot.lower_timeframe || initial.lower_timeframe;
      if (timeframes.includes(high as Timeframe)) setHigher(high as Timeframe);
      if (timeframes.includes(low as Timeframe)) setLower(low as Timeframe);
    });
    return () => {
      controller.abort();
      activeRequest.current?.abort();
      outcomeRequest.current?.abort();
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    cancelPendingRequests();
    asOfEdited.current = Boolean(researchSnapshot);
    setAsOf(
      researchSnapshot
        ? researchObservationInput(researchSnapshot.snapshot.observation_at)
        : "",
    );
    setSaved([]);
    setOutcomes([]);
    setMessage("");
    return () => activeRequest.current?.abort();
  }, [contextKey, cancelPendingRequests]);

  useEffect(() => {
    const duration = timeframeToMilliseconds(timeframe);
    if (!latest || !duration || asOfEdited.current) return;
    asOfEdited.current = true;
    setAsOf(
      researchObservationInput(
        new Date(Date.parse(latest.timestamp) + duration).toISOString(),
      ),
    );
  }, [contextKey, latest?.timestamp, timeframe]);

  useEffect(() => {
    if (!enabled || !workspace || !selectedSymbol || !source) return;
    const controller = new AbortController();
    void apiGet<ResearchSnapshot[]>("/market-research/snapshots", {
      signal: controller.signal,
      query: {
        workspace_id: workspace.id,
        symbol_id: selectedSymbol.id,
        source_id: source.id,
        limit: 10,
      },
    }).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok)
        setSaved((previous) => {
          const known = new Set<string>();
          return [...previous, ...result.data]
            .filter((record) => {
              if (known.has(record.id)) return false;
              known.add(record.id);
              return true;
            })
            .slice(0, 10);
        });
      else setMessage(result.error.message);
    });
    return () => controller.abort();
  }, [enabled, contextKey, workspace, selectedSymbol, source]);

  useEffect(() => {
    if (!researchSnapshot || !workspace) return;
    const snapshotId = researchSnapshot.id;
    const controller = new AbortController();
    outcomeRequest.current = controller;
    void apiGet<ResearchOutcome[]>(
      `/market-research/snapshots/${researchSnapshot.id}/outcomes`,
      {
        signal: controller.signal,
        query: { workspace_id: workspace.id },
      },
    ).then((result) => {
      if (
        !controller.signal.aborted &&
        outcomeRequest.current === controller &&
        currentSnapshotId.current === snapshotId &&
        result.ok
      ) {
        setOutcomes(
          result.data.filter((item) => item.snapshot_id === snapshotId),
        );
      }
    });
    return () => controller.abort();
  }, [researchSnapshot?.id, workspace, snapshotReadVersion]);

  const adopt = (record: ResearchSnapshot) => {
    if (
      record.snapshot.workspace_id !== workspace?.id ||
      record.snapshot.symbol_id !== selectedSymbol?.id ||
      record.snapshot.source_id !== source?.id
    ) {
      setMessage(
        "Select the matching symbol and data source to inspect this research.",
      );
      return;
    }
    const duration = timeframeToMilliseconds(timeframe);
    if (!duration) return;
    cancelPendingRequests();
    currentSnapshotId.current = record.id;
    if (!researchSnapshot) originalEnd.current = state.params.get("endTime");
    setAsOf(researchObservationInput(record.snapshot.observation_at));
    setHigher(record.snapshot.higher_timeframe);
    setLower(record.snapshot.lower_timeframe);
    setAdvanced(JSON.stringify(record.snapshot.configuration, null, 2));
    asOfEdited.current = true;
    setResearchSnapshot(record);
    state.setResearchOverlaysEnabled(true);
    setShowOverlays(true);
    const lastOpen =
      Math.floor(Date.parse(record.snapshot.observation_at) / duration) *
        duration -
      duration;
    state.navigate({ endTime: new Date(lastOpen).toISOString() });
    setOutcomes([]);
    setSnapshotReadVersion((version) => version + 1);
    setEvaluationAt("");
    setSaved((previous) =>
      [record, ...previous.filter((item) => item.id !== record.id)].slice(
        0,
        10,
      ),
    );
  };

  const generate = async (fromAnalysis: boolean) => {
    if (!workspace || !selectedSymbol || !source || busy) return;
    const requestScope = contextKey;
    const controller = new AbortController();
    activeRequest.current = controller;
    setBusy(true);
    setMessage("");
    try {
      const parsed: unknown = JSON.parse(
        advanced || JSON.stringify(configuration || {}),
      );
      if (
        typeof parsed !== "object" ||
        parsed === null ||
        Array.isArray(parsed)
      )
        throw new Error("Configuration must be a JSON object.");
      const config: Record<string, unknown> = {
        ...parsed,
        higher_timeframe: higher,
        lower_timeframe: lower,
      };
      delete config.higherTimeframe;
      delete config.lowerTimeframe;
      const result =
        fromAnalysis && selectedRun
          ? await apiPost<ResearchSnapshot>(
              `/analysis-runs/${selectedRun.id}/research-snapshot`,
              config,
              {
                query: { workspace_id: workspace.id },
                timeoutMs: 60000,
                signal: controller.signal,
              },
            )
          : await apiPost<ResearchSnapshot>(
              "/market-research/snapshots",
              {
                workspaceId: workspace.id,
                symbolId: selectedSymbol.id,
                sourceId: source.id,
                observationAt: researchUtcTimestamp(asOf),
                configuration: config,
              },
              { timeoutMs: 60000, signal: controller.signal },
            );
      if (
        !mounted.current ||
        currentContext.current !== requestScope ||
        controller.signal.aborted ||
        activeRequest.current !== controller
      )
        return;
      if (!result.ok) setMessage(result.error.message);
      else adopt(result.data);
    } catch (error) {
      if (
        !mounted.current ||
        currentContext.current !== requestScope ||
        controller.signal.aborted ||
        activeRequest.current !== controller
      )
        return;
      setMessage(
        error instanceof Error
          ? error.message
          : "Research could not be constructed.",
      );
    } finally {
      if (
        mounted.current &&
        currentContext.current === requestScope &&
        activeRequest.current === controller
      ) {
        activeRequest.current = null;
        setBusy(false);
      }
    }
  };

  const evaluate = async () => {
    if (!researchSnapshot || !workspace || !evaluationAt || busy) return;
    const snapshotId = researchSnapshot.id;
    const requestScope = contextKey;
    const controller = new AbortController();
    outcomeRequest.current?.abort();
    outcomeRequest.current = null;
    activeRequest.current = controller;
    setBusy(true);
    setMessage("");
    try {
      const result = await apiPost<ResearchOutcome>(
        `/market-research/snapshots/${snapshotId}/outcomes`,
        {
          horizonCandles: horizon,
          evaluatedAt: researchUtcTimestamp(evaluationAt),
        },
        {
          query: { workspace_id: workspace.id },
          timeoutMs: 60000,
          signal: controller.signal,
        },
      );
      if (
        !mounted.current ||
        currentContext.current !== requestScope ||
        currentSnapshotId.current !== snapshotId ||
        controller.signal.aborted ||
        activeRequest.current !== controller
      )
        return;
      if (!result.ok) setMessage(result.error.message);
      else if (result.data.snapshot_id === snapshotId) {
        setOutcomes((previous) => [
          ...previous.filter((item) => item.id !== result.data.id),
          result.data,
        ]);
      }
    } catch (error) {
      if (
        !mounted.current ||
        currentContext.current !== requestScope ||
        currentSnapshotId.current !== snapshotId ||
        controller.signal.aborted ||
        activeRequest.current !== controller
      )
        return;
      setMessage(
        error instanceof Error
          ? error.message
          : "Outcome evaluation could not be completed.",
      );
    } finally {
      if (
        mounted.current &&
        currentContext.current === requestScope &&
        activeRequest.current === controller
      ) {
        activeRequest.current = null;
        setBusy(false);
      }
    }
  };

  const exitSnapshot = () => {
    cancelPendingRequests();
    currentSnapshotId.current = null;
    setOutcomes([]);
    setMessage("");
    setResearchSnapshot(null);
    state.setResearchOverlaysEnabled(false);
    setShowOverlays(false);
    state.navigate({ endTime: originalEnd.current });
  };
  return {
    workspace,
    selectedSymbol,
    source,
    timeframe,
    latest,
    selectedRun,
    researchSnapshot,
    selectedDrawing,
    enabled,
    asOf,
    setAsOf: (value: string) => {
      asOfEdited.current = true;
      setAsOf(value);
    },
    higher,
    setHigher,
    lower,
    setLower,
    advanced,
    setAdvanced,
    saved,
    busy,
    message,
    outcomes: outcomes.filter(
      (item) => item.snapshot_id === researchSnapshot?.id,
    ),
    horizon,
    setHorizon,
    evaluationAt,
    setEvaluationAt,
    showOverlays,
    setShowOverlays,
    adopt,
    generate,
    evaluate,
    exitSnapshot,
  };
}
