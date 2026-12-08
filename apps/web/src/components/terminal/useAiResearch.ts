"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "@/lib/api/client";
import {
  activeAssessment,
  assessmentBase,
  type Assessment,
  type ResearchAvailability,
} from "@/lib/ai-research/types";
import { isAssessment } from "@/lib/ai-research/validation";
import type { ResearchSnapshot } from "@/lib/market-research/types";

export function useAiResearch(
  snapshot: ResearchSnapshot,
  experimentId?: string,
) {
  const workspaceId = snapshot.snapshot.workspace_id;
  const [availability, setAvailability] = useState<ResearchAvailability | null>(
    null,
  );
  const [history, setHistory] = useState<Assessment[]>([]);
  const [selected, setSelected] = useState<Assessment | null>(null);
  const [mode, setMode] = useState<"as_of" | "retrospective">("as_of");
  const [executionMode, setExecutionMode] = useState<"compact" | "detailed">(
    "compact",
  );
  const [cutoff, setCutoff] = useState(
    snapshot.snapshot.observation_at.slice(0, 16),
  );
  const [experimentOptions, setExperimentOptions] = useState<
    { id: string; name: string; status: string }[]
  >([]);
  const [experiment, setExperiment] = useState(experimentId || "");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const ownership = useRef(0);
  const responseVersion = useRef(0);
  const selectedId = useRef<string | null>(null);
  const mutation = useRef<AbortController | null>(null);
  const pendingRequest = useRef<{ identity: string; id: string } | null>(null);
  const upsert = useCallback((run: Assessment) => {
    responseVersion.current += 1;
    selectedId.current = run.id;
    setSelected(run);
    setHistory((previous) =>
      [run, ...previous.filter((item) => item.id !== run.id)].slice(0, 20),
    );
  }, []);

  useEffect(() => {
    const generation = ++ownership.current;
    const controller = new AbortController();
    mutation.current?.abort();
    pendingRequest.current = null;
    selectedId.current = null;
    setHistory([]);
    setSelected(null);
    setMessage("");
    setBusy(false);
    setAvailability(null);
    setMode("as_of");
    setCutoff(snapshot.snapshot.observation_at.slice(0, 16));
    setExperiment(experimentId || "");
    void Promise.all([
      apiGet<ResearchAvailability>(`${assessmentBase}/availability`, {
        normalize: false,
        signal: controller.signal,
      }),
      apiGet<Assessment[]>(assessmentBase, {
        normalize: false,
        signal: controller.signal,
        query: {
          workspace_id: workspaceId,
          snapshot_id: snapshot.id,
          limit: 20,
        },
      }),
    ]).then(([available, saved]) => {
      if (controller.signal.aborted || ownership.current !== generation) return;
      if (available.ok && typeof available.data?.available === "boolean")
        setAvailability(available.data);
      else
        setAvailability({
          available: false,
          reason: available.ok
            ? "AI research availability response is invalid."
            : available.error.message,
        });
      if (
        saved.ok &&
        Array.isArray(saved.data) &&
        saved.data.every(
          (item) =>
            isAssessment(item) &&
            item.workspaceId === workspaceId &&
            item.snapshotId === snapshot.id,
        )
      ) {
        selectedId.current = saved.data[0]?.id || null;
        setHistory(saved.data);
        setSelected(saved.data[0] || null);
      } else
        setMessage(
          saved.ok
            ? "Saved assessment response does not match the research contract."
            : saved.error.message,
        );
    });
    return () => {
      controller.abort();
      mutation.current?.abort();
      ownership.current += 1;
    };
  }, [
    workspaceId,
    snapshot.id,
    snapshot.snapshot.observation_at,
    experimentId,
  ]);

  useEffect(() => {
    setExperimentOptions([]);
    if (!availability?.available) return;
    const controller = new AbortController();
    const generation = ownership.current;
    void apiGet<{ id: string; name: string; status: string }[]>(
      `${assessmentBase}/evidence-options`,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId, snapshot_id: snapshot.id },
      },
    ).then((result) => {
      if (controller.signal.aborted || ownership.current !== generation) return;
      if (result.ok && Array.isArray(result.data))
        setExperimentOptions(
          result.data.filter(
            (item) =>
              item !== null &&
              typeof item === "object" &&
              typeof item.id === "string" &&
              typeof item.name === "string" &&
              typeof item.status === "string",
          ),
        );
    });
    return () => controller.abort();
  }, [availability?.available, workspaceId, snapshot.id]);

  useEffect(() => {
    if (!activeAssessment(selected)) return;
    const id = selected!.id;
    const generation = ownership.current;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const requestVersion = responseVersion.current;
      const response = await apiGet<Assessment>(`${assessmentBase}/${id}`, {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId },
      });
      if (
        controller.signal.aborted ||
        generation !== ownership.current ||
        selectedId.current !== id
      )
        return;
      if (requestVersion !== responseVersion.current) {
        timer = setTimeout(() => void poll(), 1000);
        return;
      }
      if (
        response.ok &&
        isAssessment(response.data) &&
        response.data.workspaceId === workspaceId &&
        response.data.snapshotId === snapshot.id
      ) {
        upsert(response.data);
        setMessage("");
        if (activeAssessment(response.data))
          timer = setTimeout(() => void poll(), 2000);
      } else {
        setMessage(
          response.ok
            ? "Assessment response does not match the selected snapshot."
            : response.error.message,
        );
        timer = setTimeout(() => void poll(), 5000);
      }
    };
    timer = setTimeout(() => void poll(), 1000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [selected?.id, selected?.status, workspaceId, upsert]);

  const submit = async (reassess = false) => {
    if (busy) return;
    const generation = ownership.current;
    const body = {
      workspaceId,
      snapshotId: snapshot.id,
      mode,
      executionMode,
      experimentIds: experiment.trim() ? [experiment.trim()] : [],
      evidenceCutoff: mode === "retrospective" ? `${cutoff}:00Z` : null,
      reassessmentOf: reassess ? selected?.id : null,
    };
    const identity = JSON.stringify(body);
    if (pendingRequest.current?.identity !== identity)
      pendingRequest.current = { identity, id: crypto.randomUUID() };
    const controller = new AbortController();
    mutation.current?.abort();
    mutation.current = controller;
    responseVersion.current += 1;
    setBusy(true);
    setMessage("");
    const response = await apiPost<Assessment>(
      assessmentBase,
      { ...body, requestId: pendingRequest.current.id },
      { normalize: false, signal: controller.signal, timeoutMs: 20000 },
    );
    if (controller.signal.aborted || generation !== ownership.current) return;
    setBusy(false);
    if (
      !response.ok ||
      !isAssessment(response.data) ||
      response.data.workspaceId !== workspaceId ||
      response.data.snapshotId !== snapshot.id
    ) {
      setMessage(
        response.ok
          ? "Assessment response does not match the selected snapshot."
          : response.error.message,
      );
      return;
    }
    pendingRequest.current = null;
    upsert(response.data);
  };

  const action = async (operation: "cancel" | "retry") => {
    if (!selected || busy) return;
    const generation = ownership.current;
    const controller = new AbortController();
    mutation.current?.abort();
    mutation.current = controller;
    responseVersion.current += 1;
    setBusy(true);
    setMessage("");
    const response = await apiPost<Assessment>(
      `${assessmentBase}/${selected.id}/${operation}`,
      undefined,
      {
        normalize: false,
        signal: controller.signal,
        query: { workspace_id: workspaceId },
      },
    );
    if (controller.signal.aborted || generation !== ownership.current) return;
    setBusy(false);
    if (
      response.ok &&
      isAssessment(response.data) &&
      response.data.workspaceId === workspaceId &&
      response.data.snapshotId === snapshot.id
    )
      upsert(response.data);
    else
      setMessage(
        response.ok
          ? "Assessment response does not match the selected snapshot."
          : response.error.message,
      );
  };
  const selectAssessment = (value: Assessment | null) => {
    selectedId.current = value?.id || null;
    setSelected(value);
  };
  return {
    availability,
    history,
    selected,
    setSelected: selectAssessment,
    mode,
    setMode,
    executionMode,
    setExecutionMode,
    cutoff,
    setCutoff,
    experiment,
    experimentOptions,
    setExperiment,
    message,
    busy,
    submit,
    action,
  };
}
