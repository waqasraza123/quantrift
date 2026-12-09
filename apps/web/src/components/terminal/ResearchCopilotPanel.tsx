"use client";

import { useEffect, useRef, useState } from "react";
import { apiGet } from "@/lib/api/client";
import type { Citation } from "@/lib/research-copilot/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import {
  researchLabel,
  researchTimestamp,
} from "@/lib/market-research/presentation";
import { restoreResearchConfiguration } from "@/lib/indicator-studio/restore";
import { timeframes } from "@/lib/terminal/types";
import { timeframeToMilliseconds } from "@/lib/charts/candles";
import { CopilotContextControls } from "./CopilotContextControls";
import { CopilotPreferences } from "./CopilotPreferences";
import { CopilotMarkdown } from "./CopilotMarkdown";
import { CopilotResponse } from "./CopilotResponse";
import { useResearchCopilot } from "./useResearchCopilot";
import type { TerminalWorkspaceState } from "./useTerminalWorkspace";

export function ResearchCopilotPanel({
  state,
}: {
  state: TerminalWorkspaceState;
}) {
  const chat = useResearchCopilot(state);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [target, setTarget] = useState<{
    snapshot: ResearchSnapshot;
    citation: Citation;
  } | null>(null);
  const [opening, setOpening] = useState(false);
  const [pendingChart, setPendingChart] = useState<typeof target>(null);
  const inspection = useRef<AbortController | null>(null);
  const scope = `${state.workspace?.id}:${chat.conversation?.id}:${chat.context?.id}`;
  const latestScope = useRef(scope);
  latestScope.current = scope;

  useEffect(() => () => inspection.current?.abort(), []);

  useEffect(() => {
    setTitle(chat.conversation?.title || "");
    setDeleting(false);
    setTarget(null);
    setPendingChart(null);
    setOpening(false);
    inspection.current?.abort();
  }, [chat.context?.id, chat.conversation?.id, state.workspace?.id]);

  useEffect(() => {
    if (!pendingChart) return;
    const record = pendingChart.snapshot;
    const desiredFrame =
      pendingChart.citation.chartReferences[0]?.timeframe ||
      (typeof record.snapshot.native_indicator_evidence?.configuration
        .timeframe === "string"
        ? record.snapshot.native_indicator_evidence.configuration.timeframe
        : record.snapshot.lower_timeframe);
    if (
      state.selectedSymbol?.id !== record.snapshot.symbol_id ||
      state.source?.id !== record.snapshot.source_id ||
      state.timeframe !== desiredFrame
    )
      return;
    if (state.researchSnapshot?.id !== record.id) {
      state.setResearchSnapshot(record);
      state.setResearchOverlaysEnabled(true);
      return;
    }
    if (record.snapshot.native_indicator_evidence) {
      if (
        !state.nativeStudio.response ||
        Date.parse(state.nativeStudio.response.dataset.observation_at) !==
          Date.parse(record.snapshot.observation_at)
      )
        return;
      const instanceId = pendingChart.citation.evidence.payload.instanceId;
      const indicator = state.nativeStudio.response.indicators.find(
        (item) => item.instance_id === instanceId,
      );
      const zoneId = pendingChart.citation.evidence.payload.id;
      if (indicator || typeof zoneId === "string") {
        state.setNativeEvidence(indicator?.evidence_id || String(zoneId));
        state.nativeStudio.modify((current) => ({
          ...current,
          dashboard_mode: "detailed",
        }));
        state.update({ analystOpen: true });
      }
    }
    const reference = pendingChart.citation.chartReferences[0];
    if (reference) {
      state.setResearchFocus({
        snapshotId: record.id,
        timestamp: reference.timestamp,
        timeframe: reference.timeframe,
      });
      if (reference.patternId)
        state.setSelectedDrawing(`research:${reference.patternId}`);
    }
    setPendingChart(null);
  }, [
    pendingChart,
    state.selectedSymbol?.id,
    state.source?.id,
    state.timeframe,
    state.researchSnapshot?.id,
    state.nativeStudio.response?.calculation_identity,
  ]);

  const inspect = async (citation: Citation) => {
    if (
      ["research_digest", "research_discovery"].includes(
        citation.evidence.artifactType,
      )
    ) {
      const parameter =
        citation.evidence.artifactType === "research_digest"
          ? "runId"
          : "observationId";
      if (state.workspace)
        window.location.assign(
          `/terminal/research-scanner?${new URLSearchParams({ workspaceId: state.workspace.id, [parameter]: citation.evidence.artifactId })}`,
        );
      return;
    }
    if (citation.simulationId) {
      state.setPaperLabRunId(citation.simulationId);
      state.setBottomTab("Paper Lab");
      return;
    }
    if (!citation.snapshotId) {
      chat.setError(
        "No original chart snapshot is attached to this simulation record.",
      );
      return;
    }
    if (!state.workspace) return;
    inspection.current?.abort();
    const controller = new AbortController();
    inspection.current = controller;
    const owner = latestScope.current;
    setOpening(true);
    setTarget(null);
    const response = await apiGet<ResearchSnapshot>(
      `/market-research/snapshots/${citation.snapshotId}`,
      {
        signal: controller.signal,
        query: { workspace_id: state.workspace.id },
      },
    );
    if (controller.signal.aborted || owner !== latestScope.current) return;
    setOpening(false);
    if (!response.ok) {
      chat.setError(response.error.message);
      return;
    }
    if (
      response.data.id !== citation.snapshotId ||
      response.data.snapshot.workspace_id !== state.workspace.id
    ) {
      chat.setError(
        "Chart citation does not match its authorized historical target.",
      );
      return;
    }
    setTarget({ snapshot: response.data, citation });
  };
  const navigateCitation = () => {
    if (!target) return;
    const record = target.snapshot;
    const reference = target.citation.chartReferences[0];
    const timeframe =
      reference?.timeframe ||
      (typeof record.snapshot.native_indicator_evidence?.configuration
        .timeframe === "string"
        ? record.snapshot.native_indicator_evidence.configuration.timeframe
        : record.snapshot.lower_timeframe);
    const duration = timeframeToMilliseconds(timeframe);
    if (
      !duration ||
      !timeframes.includes(timeframe as (typeof timeframes)[number])
    ) {
      chat.setError("The cited historical timeframe is unavailable.");
      return;
    }
    const lastOpen =
      Math.floor(Date.parse(record.snapshot.observation_at) / duration) *
        duration -
      duration;
    const endTime = reference
      ? Math.min(lastOpen, Date.parse(reference.timestamp) + duration * 50)
      : lastOpen;
    const native = record.snapshot.native_indicator_evidence;
    const complete = state.nativeStudio.templates.find(
      (item) => item.id === "complete_intelligence",
    )?.configuration;
    if (native && complete) {
      try {
        state.nativeStudio.modify((current) =>
          restoreResearchConfiguration(current, native, complete),
        );
      } catch (error) {
        chat.setError(
          error instanceof Error
            ? error.message
            : "Saved native settings could not be restored.",
        );
        return;
      }
    }
    state.navigate({
      symbolId: record.snapshot.symbol_id,
      sourceId: record.snapshot.source_id,
      timeframe,
      endTime: new Date(endTime).toISOString(),
      nativeObservation: record.snapshot.native_indicator_evidence
        ? record.snapshot.observation_at
        : null,
      signalId: null,
      analysisRunId: null,
    });
    setPendingChart(target);
    state.setResearchOverlaysEnabled(true);
    setTarget(null);
  };
  const selectedScope = chat.context?.context;
  const questions = selectedScope?.selection.snapshotId
    ? [
        "Explain the stored price structure.",
        "Do the stored RSI and MACD observations agree?",
        "Compare the higher and lower timeframes.",
        "What happened in comparable historical observations?",
        "Are saved reviewer findings available for this observation?",
        "Explain the historical sample limitations.",
        ...(selectedScope.selection.mode === "retrospective"
          ? ["What actually happened afterward?"]
          : []),
      ]
    : [
        "Explain how RSI and MACD measure momentum differently.",
        "Explain why historical frequencies are uncertain.",
      ];
  if (
    state.nativeActive &&
    chat.context &&
    Date.parse(chat.context.context.evidenceCutoff) >
      Date.parse(state.params.get("nativeObservation") || "")
  )
    return (
      <div className="qt-copilot">
        <p>
          The conversation belongs to a later historical context. Its content is
          withheld while inspecting this earlier chart cutoff.
        </p>
        {chat.active ? (
          <button
            disabled={chat.busy}
            onClick={() => void chat.cancel(chat.active!)}
          >
            Cancel existing response
          </button>
        ) : (
          <button
            disabled={chat.busy}
            onClick={() => chat.selectConversation(null)}
          >
            Choose another conversation
          </button>
        )}
      </div>
    );
  return (
    <div className="qt-copilot" aria-label="QuantRift research copilot">
      <div className="qt-section-label">
        QUANTRIFT COPILOT<span>Historical research and education</span>
      </div>
      <p>
        Questions retrieve stored evidence. Conversations and previous AI
        explanations do not establish market facts.
      </p>
      {!state.nativeActive && (
        <>
          <button
            className="qt-text-button"
            type="button"
            onClick={() => {
              state.setBottomTab("Futures");
              state.update({ bottomOpen: true });
            }}
          >
            Find Binance Futures long & short candidates
          </button>
        </>
      )}
      {state.nativeQuestion && (
        <section aria-label="Selected native observation">
          <p>
            The chart observation was saved with versioned native evidence.
            Start a separate conversation to use this context; current responses
            keep their original context.
          </p>
          <button
            type="button"
            disabled={
              chat.busy ||
              !!chat.active ||
              !chat.availability?.available ||
              !chat.availability.canGenerate ||
              state.researchSnapshot?.id !== state.nativeQuestion.snapshotId
            }
            onClick={async () => {
              const question = state.nativeQuestion?.question;
              if (!question) return;
              const created = await chat.newConversation();
              if (created) {
                chat.setDraft(question);
                state.setNativeQuestion(null);
              }
            }}
          >
            Use saved native observation & prepare question
          </button>
        </section>
      )}
      {chat.error && <p role="alert">{chat.error}</p>}
      {!chat.availability && <p role="status">Loading copilot availability…</p>}
      {chat.availability && !chat.availability.available && (
        <p className="qt-notice">
          {chat.availability.reason} Saved conversations remain readable.
        </p>
      )}
      <div className="qt-intelligence-controls">
        <label>
          Research conversations
          <select
            aria-label="Research conversations"
            value={chat.conversation?.id || ""}
            disabled={chat.busy}
            onChange={(event) =>
              chat.selectConversation(
                chat.conversations.find(
                  (item) => item.id === event.target.value,
                ) || null,
              )
            }
          >
            <option value="">Select a saved conversation</option>
            {chat.conversations.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </select>
        </label>
        <button
          disabled={
            chat.busy ||
            !!chat.active ||
            !chat.availability?.available ||
            !chat.availability.canGenerate
          }
          onClick={() => void chat.newConversation()}
        >
          New research conversation
        </button>
      </div>
      {chat.conversation && (
        <>
          <details>
            <summary>Conversation controls</summary>
            <label>
              Conversation title
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={120}
              />
            </label>
            <button
              disabled={chat.busy || !title.trim()}
              onClick={() => void chat.rename(title)}
            >
              Rename conversation
            </button>
            <button onClick={() => void chat.exportHistory()}>
              Export history page
            </button>
            <button disabled={chat.busy} onClick={() => setDeleting(true)}>
              Delete conversation
            </button>
            {deleting && (
              <p>
                Deletion hides this conversation and cancels active generation.
                Retention cleanup removes its stored content after the worker
                grace period.{" "}
                <button onClick={() => void chat.remove()}>
                  Confirm deletion
                </button>
                <button onClick={() => setDeleting(false)}>
                  Keep conversation
                </button>
              </p>
            )}
          </details>
          <CopilotContextControls state={state} chat={chat} />
          <label>
            <input
              type="checkbox"
              checked={chat.allContexts}
              onChange={(event) => chat.setAllContexts(event.target.checked)}
            />{" "}
            Show earlier context versions, including separately labeled
            hindsight
          </label>
          {chat.allContexts && (
            <p className="qt-notice">
              Earlier context messages may contain retrospective information.
              They are not passed into the current as-of conversation.
            </p>
          )}
          {chat.messages.length > 0 && chat.messages.length < 200 && (
            <button onClick={() => void chat.loadEarlier()}>
              Load earlier messages
            </button>
          )}
          <div
            className="qt-copilot-messages"
            aria-label="Conversation messages"
            aria-live="polite"
          >
            {chat.messages.map((message) => (
              <article
                key={message.id}
                className={`qt-copilot-message qt-copilot-${message.role}`}
              >
                <header>
                  <strong>
                    {message.role === "user" ? "You" : "QuantRift Copilot"}
                  </strong>{" "}
                  · {researchTimestamp(message.createdAt)} · context{" "}
                  {chat.contexts.find((item) => item.id === message.contextId)
                    ?.context.selection.mode || "earlier historical context"}
                </header>
                {message.role === "user" ? (
                  <CopilotMarkdown text={message.text || ""} />
                ) : message.response ? (
                  <CopilotResponse
                    response={message.response}
                    onCitation={(citation) => void inspect(citation)}
                  />
                ) : (
                  <>
                    <p role="status">
                      {researchLabel(message.status)} ·{" "}
                      {researchLabel(message.stage)}
                    </p>
                    {message.errorMessage && (
                      <p role="alert">{message.errorMessage}</p>
                    )}
                    {!isActiveStatus(message.status) && (
                      <p>
                        No validated conversational answer is available for this
                        request.
                      </p>
                    )}
                  </>
                )}
                {message.role === "assistant" &&
                  ["failed", "blocked", "cancelled", "incomplete"].includes(
                    message.status,
                  ) && (
                    <p>
                      Retry creates an explicit new attempt and may consume
                      another AI credit.
                      <button
                        disabled={
                          chat.busy ||
                          !!chat.active ||
                          message.contextId !== chat.context?.id ||
                          !chat.availability?.available
                        }
                        onClick={() => void chat.retry(message)}
                      >
                        Retry response
                      </button>
                    </p>
                  )}
                {message.usage.length > 0 && (
                  <details>
                    <summary>Recorded usage</summary>
                    {message.usage.map((item, index) => (
                      <p key={index}>
                        {item.stage}: {item.status}, input{" "}
                        {item.inputTokens ?? "unavailable"}, output{" "}
                        {item.outputTokens ?? "unavailable"},{" "}
                        {item.latencyMs ?? "unavailable"} ms
                      </p>
                    ))}
                  </details>
                )}
              </article>
            ))}
          </div>
          {chat.active && (
            <section aria-label="Research progress">
              <p role="status">
                Research response: {researchLabel(chat.active.stage)}. Content
                is released only after validation.
              </p>
              <ol>
                {chat.progress.map((event) => (
                  <li key={event.id}>{researchLabel(event.stage)}</li>
                ))}
              </ol>
              <button
                disabled={chat.busy}
                onClick={() => void chat.cancel(chat.active!)}
              >
                Cancel response
              </button>
            </section>
          )}
          <div className="qt-copilot-suggestions">
            {questions.map((question) => (
              <button
                key={question}
                disabled={!!chat.active || chat.busy}
                onClick={() => chat.setDraft(question)}
              >
                {question}
              </button>
            ))}
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void chat.send();
            }}
          >
            <label>
              Research question
              <textarea
                value={chat.draft}
                onChange={(event) => chat.setDraft(event.target.value)}
                maxLength={chat.availability?.maxMessageChars || 4000}
                rows={3}
                placeholder="Ask about the selected historical research…"
              />
            </label>
            <p>
              Keep credentials, personal balances and personal investment
              instructions out of this conversation.
            </p>
            <button
              type="submit"
              disabled={
                chat.busy ||
                !!chat.active ||
                !chat.context ||
                !chat.draft.trim() ||
                !chat.availability?.available ||
                !chat.availability.canGenerate
              }
            >
              Send research question
            </button>
          </form>
        </>
      )}
      {opening && <p role="status">Resolving stored chart evidence…</p>}
      {target && (
        <section aria-label="Chart citation target">
          <h4>Historical chart target</h4>
          <p>
            {target.snapshot.snapshot.symbol} ·{" "}
            {researchTimestamp(target.snapshot.snapshot.observation_at)} ·{" "}
            {target.citation.evidence.label}
          </p>
          <p>Chart navigation does not change the conversation context.</p>
          {selectedScope?.selection.mode === "as_of" &&
          Date.parse(target.snapshot.snapshot.observation_at) >
            Date.parse(selectedScope.evidenceCutoff) ? (
            <p>
              Explicitly change research mode before navigating to this later
              observation.
            </p>
          ) : (
            <button onClick={navigateCitation}>
              Open cited historical snapshot and highlight evidence
            </button>
          )}
          <button onClick={() => setTarget(null)}>Keep current chart</button>
        </section>
      )}
      {pendingChart && (
        <p role="status">
          Opening the explicitly selected historical symbol and source.
          Conversation context remains unchanged.
        </p>
      )}
      <CopilotPreferences chat={chat} />
    </div>
  );
}

function isActiveStatus(status: string) {
  return ["queued", "running"].includes(status);
}
