"use client";

import { useEffect, useState } from "react";
import { apiGet } from "@/lib/api/client";
import type { Selection } from "@/lib/research-copilot/types";
import {
  researchLabel,
  researchTimestamp,
  researchObservationInput,
  researchUtcTimestamp,
} from "@/lib/market-research/presentation";
import type { ResearchCopilotState } from "./useResearchCopilot";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function CopilotContextControls({
  state,
  chat,
}: {
  state: TerminalWorkspaceState;
  chat: ResearchCopilotState;
}) {
  const [selection, setSelection] = useState<Selection>({
    snapshotId: null,
    mode: "as_of",
    evidenceCutoff: null,
    experimentId: null,
    assessmentId: null,
    patternId: null,
  });
  const [cutoff, setCutoff] = useState("");
  const [experiments, setExperiments] = useState<
    { id: string; name: string }[]
  >([]);
  const [assessments, setAssessments] = useState<
    {
      id: string;
      createdAt: string;
      status: string;
      context: { mode: string };
    }[]
  >([]);
  useEffect(() => {
    if (chat.context) {
      setSelection(chat.context.context.selection);
      setCutoff(researchObservationInput(chat.context.context.evidenceCutoff));
    }
  }, [chat.context?.id, chat.conversation?.id, state.workspace?.id]);
  useEffect(() => {
    setExperiments([]);
    setAssessments([]);
    if (
      !selection.snapshotId ||
      !state.workspace ||
      !chat.availability?.available
    )
      return;
    const controller = new AbortController();
    void Promise.all([
      apiGet<{ id: string; name: string }[]>(
        "/market-research/assessments/evidence-options",
        {
          normalize: false,
          signal: controller.signal,
          query: {
            workspace_id: state.workspace.id,
            snapshot_id: selection.snapshotId,
          },
        },
      ),
      apiGet<typeof assessments>("/market-research/assessments", {
        normalize: false,
        signal: controller.signal,
        query: {
          workspace_id: state.workspace.id,
          snapshot_id: selection.snapshotId,
          limit: 5,
        },
      }),
    ]).then(([history, reviews]) => {
      if (controller.signal.aborted) return;
      if (history.ok && Array.isArray(history.data))
        setExperiments(history.data);
      if (reviews.ok && Array.isArray(reviews.data))
        setAssessments(
          reviews.data.filter((item) => item.status === "completed"),
        );
    });
    return () => controller.abort();
  }, [selection.snapshotId, state.workspace?.id, chat.availability?.available]);
  const applyContext = () => {
    try {
      const evidenceCutoff =
        selection.mode === "retrospective"
          ? researchUtcTimestamp(cutoff)
          : null;
      void chat.changeContext({ ...selection, evidenceCutoff });
    } catch (error) {
      chat.setError(
        error instanceof Error ? error.message : "The UTC cutoff is invalid.",
      );
    }
  };
  const selectedScope = chat.context?.context;
  return (
    <section aria-label="Active research context">
      <h3>Active research context</h3>
      {selectedScope?.selection.simulationId && (
        <p>
          Completed virtual simulation: {selectedScope.selection.simulationId}.
          Accounting and reviews are separate hindsight evidence.
        </p>
      )}
      {selectedScope ? (
        <p>
          {selectedScope.symbol || "General education · no selected market"} ·{" "}
          {selectedScope.observationAt
            ? researchTimestamp(selectedScope.observationAt)
            : "No historical observation selected"}{" "}
          · {selectedScope.higherTimeframe || "—"}/
          {selectedScope.lowerTimeframe || "—"} ·{" "}
          {researchLabel(selectedScope.selection.mode)}
          <br />
          Evidence cutoff {researchTimestamp(selectedScope.evidenceCutoff)}
          <br />
          Historical experiment:{" "}
          {selectedScope.selection.experimentId || "Not selected"} · AI
          assessment:{" "}
          {selectedScope.selection.assessmentId ||
            "Latest eligible saved assessment"}
        </p>
      ) : (
        <p role="status">Loading saved research context…</p>
      )}
      <details>
        <summary>Explicitly change historical context</summary>
        <p>
          Changing mode or snapshot creates a new context version. Earlier
          messages remain in history and are excluded from the new model input.
        </p>
        <button
          disabled={!!chat.active || chat.busy || !state.researchSnapshot}
          onClick={() =>
            setSelection({
              snapshotId: state.researchSnapshot?.id || null,
              mode: "as_of",
              evidenceCutoff: null,
              experimentId: null,
              assessmentId: null,
              patternId: null,
            })
          }
        >
          Use selected historical chart snapshot
        </button>
        <label>
          Previously selected context
          <select
            value=""
            disabled={!!chat.active || chat.busy}
            onChange={(event) => {
              const old = chat.contexts.find(
                (item) => item.id === event.target.value,
              );
              if (old) {
                setSelection(old.context.selection);
                setCutoff(researchObservationInput(old.context.evidenceCutoff));
              }
            }}
          >
            <option value="">Choose previous historical selection</option>
            {chat.contexts.map((item) => (
              <option key={item.id} value={item.id}>
                {item.context.symbol || "Education"} ·{" "}
                {item.context.observationAt || item.createdAt} ·{" "}
                {item.context.selection.mode}
              </option>
            ))}
          </select>
        </label>
        <p>Selected snapshot: {selection.snapshotId || "General education"}</p>
        <label>
          Research mode
          <select
            value={selection.mode}
            disabled={!!chat.active || chat.busy}
            onChange={(event) =>
              setSelection({
                ...selection,
                mode: event.target.value as Selection["mode"],
                simulationId:
                  event.target.value === "as_of"
                    ? null
                    : selection.simulationId,
                evidenceCutoff: null,
              })
            }
          >
            <option value="as_of">As-of · exclude later outcomes</option>
            <option value="retrospective">
              Retrospective · explicitly include hindsight
            </option>
          </select>
        </label>
        {selection.mode === "retrospective" && (
          <label>
            Evidence cutoff (UTC)
            <input
              type="datetime-local"
              step="0.001"
              value={cutoff}
              onChange={(event) => setCutoff(event.target.value)}
            />
          </label>
        )}
        <label>
          Historical experiment
          <select
            value={selection.experimentId || ""}
            onChange={(event) =>
              setSelection({
                ...selection,
                experimentId: event.target.value || null,
              })
            }
          >
            <option value="">Choose compatible research when needed</option>
            {experiments.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Saved AI assessment
          <select
            value={selection.assessmentId || ""}
            onChange={(event) =>
              setSelection({
                ...selection,
                assessmentId: event.target.value || null,
              })
            }
          >
            <option value="">Latest eligible completed assessment</option>
            {assessments.map((item) => (
              <option key={item.id} value={item.id}>
                {researchTimestamp(item.createdAt)} · {item.context.mode}
              </option>
            ))}
          </select>
        </label>
        <button
          disabled={
            !!chat.active ||
            chat.busy ||
            (selection.mode === "retrospective" && !cutoff)
          }
          onClick={applyContext}
        >
          Apply research context explicitly
        </button>
      </details>
    </section>
  );
}
