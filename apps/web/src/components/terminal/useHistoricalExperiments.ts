"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";
import {
  researchBase,
  type HistoricalExperiment,
  type ResearchAvailability,
} from "@/lib/historical-research/types";
import {
  researchObservationInput,
  researchUtcTimestamp,
} from "@/lib/market-research/presentation";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function useHistoricalExperiments(state: TerminalWorkspaceState) {
  const workspaceId = state.workspace?.id;
  const params = useSearchParams();
  const requestedExperiment = params.get("researchExperimentId");
  const [availability, setAvailability] = useState<ResearchAvailability | null>(
    null,
  );
  const [runs, setRuns] = useState<HistoricalExperiment[]>([]);
  const [selected, setSelected] = useState<HistoricalExperiment | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(() => {
    const historicalAt =
      state.scannerObservation?.observation.observation_at ||
      state.researchSnapshot?.snapshot.observation_at ||
      params.get("nativeObservation");
    const end = historicalAt
      ? Date.parse(historicalAt)
      : Math.floor(Date.now() / 300000) * 300000;
    return {
      name: "Historical market observations",
      start: researchObservationInput(
        new Date(end - 7 * 86400000).toISOString(),
      ),
      end: researchObservationInput(new Date(end).toISOString()),
      cutoff: researchObservationInput(new Date(end).toISOString()),
      development: researchObservationInput(
        new Date(end - 3 * 86400000).toISOString(),
      ),
      validation: researchObservationInput(
        new Date(end - 86400000).toISOString(),
      ),
      higher: "1h",
      lower: "5m",
      cadence: 1,
      horizons: "15,30,60,120,240,1440",
      symbols: state.selectedSymbol ? [state.selectedSymbol.id] : [],
      source: state.source?.id || "",
      patterns: [] as string[],
      advanced: JSON.stringify(
        {
          sampling_policy: "non_overlapping",
          cohort_dimensions: ["pattern_type", "trend", "volatility"],
          cohort_filters: [],
          confidence_level: "0.95",
          revision: "1",
        },
        null,
        2,
      ),
    };
  });
  const scope = useRef(workspaceId);
  scope.current = workspaceId;
  const mounted = useRef(true);
  const selectedId = useRef<string | null>(null);
  const selectionEpoch = useRef(0);
  const mutation = useRef<AbortController | null>(null);
  const select = useCallback((run: HistoricalExperiment) => {
    selectionEpoch.current += 1;
    mutation.current?.abort();
    mutation.current = null;
    selectedId.current = run.id;
    setSelected(run);
    setBusy(false);
    setMessage("");
  }, []);
  const remember = useCallback((run: HistoricalExperiment) => {
    setRuns((previous) =>
      [run, ...previous.filter((item) => item.id !== run.id)].slice(0, 100),
    );
  }, []);
  useEffect(() => {
    mounted.current = true;
    setSelected(null);
    selectedId.current = null;
    setRuns([]);
    setMessage("");
    const controller = new AbortController();
    void apiGet<ResearchAvailability>(`${researchBase}/configuration`, {
      signal: controller.signal,
      optional: true,
    }).then(async (result) => {
      if (controller.signal.aborted) return;
      if (!result.ok) {
        setMessage(result.error.message);
        return;
      }
      setAvailability(result.data);
      if (!workspaceId) return;
      const listed = await apiGet<HistoricalExperiment[]>(
        `${researchBase}/runs`,
        {
          signal: controller.signal,
          query: { workspace_id: workspaceId, limit: 20 },
        },
      );
      if (controller.signal.aborted) return;
      if (listed.ok)
        setRuns((previous) => {
          const known = new Set<string>();
          return [...previous, ...listed.data]
            .filter((run) => {
              if (known.has(run.id)) return false;
              known.add(run.id);
              return true;
            })
            .slice(0, 100);
        });
      else setMessage(listed.error.message);
    });
    return () => {
      mounted.current = false;
      controller.abort();
      mutation.current?.abort();
    };
  }, [workspaceId]);
  useEffect(() => {
    if (!workspaceId || !requestedExperiment) return;
    const controller = new AbortController();
    void apiGet<HistoricalExperiment>(
      `${researchBase}/runs/${requestedExperiment}`,
      { signal: controller.signal, query: { workspace_id: workspaceId } },
    ).then((result) => {
      if (controller.signal.aborted || scope.current !== workspaceId) return;
      if (result.ok && result.data.workspace_id === workspaceId) {
        remember(result.data);
        select(result.data);
      } else if (!result.ok) setMessage(result.error.message);
    });
    return () => controller.abort();
  }, [workspaceId, requestedExperiment, remember, select]);
  useEffect(() => {
    if (!form.source && state.source)
      setForm((previous) => ({ ...previous, source: state.source!.id }));
  }, [state.source, form.source]);
  useEffect(() => {
    if (
      !workspaceId ||
      !selected ||
      !["queued", "running"].includes(selected.status)
    )
      return;
    const controller = new AbortController();
    const runId = selected.id;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      if (controller.signal.aborted) return;
      if (document.visibilityState === "visible") {
        const epoch = selectionEpoch.current;
        const result = await apiGet<HistoricalExperiment>(
          `${researchBase}/runs/${runId}`,
          { signal: controller.signal, query: { workspace_id: workspaceId } },
        );
        if (
          controller.signal.aborted ||
          scope.current !== workspaceId ||
          selectedId.current !== runId
        )
          return;
        if (result.ok && epoch === selectionEpoch.current) {
          setSelected(result.data);
          remember(result.data);
        } else if (!result.ok) setMessage(result.error.message);
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 2500);
    };
    timer = setTimeout(poll, 1000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [workspaceId, selected?.id, selected?.status, remember]);

  const submit = async () => {
    if (!workspaceId || busy) return;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    setMessage("");
    try {
      const advanced: unknown = JSON.parse(form.advanced);
      if (!advanced || typeof advanced !== "object" || Array.isArray(advanced))
        throw new Error("Research parameters must be a JSON object.");
      const extra = { ...advanced } as Record<string, unknown>;
      const rawConfiguration = extra.research_configuration;
      const configuration =
        rawConfiguration &&
        typeof rawConfiguration === "object" &&
        !Array.isArray(rawConfiguration)
          ? rawConfiguration
          : {};
      const payload = {
        ...extra,
        workspace_id: workspaceId,
        name: form.name,
        series: form.symbols.map((symbol_id) => ({
          symbol_id,
          source_id: form.source,
        })),
        start_at: researchUtcTimestamp(form.start),
        end_at: researchUtcTimestamp(form.end),
        data_cutoff_at: researchUtcTimestamp(form.cutoff),
        partition_boundaries: [
          researchUtcTimestamp(form.development),
          researchUtcTimestamp(form.validation),
        ],
        cadence_candles: form.cadence,
        horizons_minutes: form.horizons
          .split(",")
          .map((value) => Number(value.trim())),
        pattern_types: form.patterns,
        research_configuration: {
          ...configuration,
          higher_timeframe: form.higher,
          lower_timeframe: form.lower,
        },
      };
      const result = await apiPost<HistoricalExperiment>(
        `${researchBase}/runs`,
        payload,
        { signal: controller.signal, timeoutMs: 30000 },
      );
      if (
        !mounted.current ||
        scope.current !== workspaceId ||
        mutation.current !== controller ||
        controller.signal.aborted
      )
        return;
      if (!result.ok) setMessage(result.error.message);
      else {
        remember(result.data);
        select(result.data);
      }
    } catch (error) {
      if (
        mounted.current &&
        !controller.signal.aborted &&
        mutation.current === controller
      )
        setMessage(
          error instanceof Error
            ? error.message
            : "Experiment could not be submitted.",
        );
    } finally {
      if (mounted.current && mutation.current === controller) {
        mutation.current = null;
        setBusy(false);
      }
    }
  };
  const control = async (action: "cancel" | "retry") => {
    if (!selected || !workspaceId || busy) return;
    const runId = selected.id;
    selectionEpoch.current += 1;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    setMessage("");
    const result = await apiPost<HistoricalExperiment>(
      `${researchBase}/runs/${runId}/${action}`,
      action === "retry"
        ? { reason: "Operator requested checkpoint recovery" }
        : undefined,
      { signal: controller.signal, query: { workspace_id: workspaceId } },
    );
    if (
      !mounted.current ||
      scope.current !== workspaceId ||
      selectedId.current !== runId ||
      controller.signal.aborted ||
      mutation.current !== controller
    )
      return;
    mutation.current = null;
    setBusy(false);
    selectionEpoch.current += 1;
    if (result.ok) {
      setSelected(result.data);
      remember(result.data);
    } else setMessage(result.error.message);
  };
  return {
    availability,
    runs,
    selected,
    select,
    message,
    busy,
    form,
    setForm,
    submit,
    control,
  };
}
