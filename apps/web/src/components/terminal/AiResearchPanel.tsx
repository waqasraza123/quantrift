"use client";

import { useId } from "react";
import {
  activeAssessment,
  type CriticalReview,
  type EvidenceRecord,
  type ResearchClaim,
} from "@/lib/ai-research/types";
import type { ResearchSnapshot } from "@/lib/market-research/types";
import {
  researchLabel,
  researchTimestamp,
} from "@/lib/market-research/presentation";
import { useAiResearch } from "./useAiResearch";

function deterministicValue(
  record: EvidenceRecord | undefined,
  path: string[],
): string {
  let value: unknown = record?.payload;
  for (const key of path) {
    if (Array.isArray(value)) value = value[Number(key)];
    else if (value !== null && typeof value === "object")
      value = (value as Record<string, unknown>)[key];
    else return "Unavailable";
  }
  return typeof value === "string" || typeof value === "number"
    ? String(value)
    : "Unavailable";
}

export function AiResearchPanel({
  snapshot,
  experimentId,
}: {
  snapshot: ResearchSnapshot;
  experimentId?: string;
}) {
  const state = useAiResearch(snapshot, experimentId);
  const prefix = useId();
  const run = state.selected;
  const evidence = run?.context.evidence || [];
  const evidenceAnchor = (id: string) => `${prefix}-${id}`;
  const revealEvidence = (id: string) => {
    let element = document.getElementById(id);
    while (element) {
      if (element instanceof HTMLDetailsElement) element.open = true;
      element = element.parentElement;
    }
  };
  const refs = (ids: string[]) =>
    ids.map((id) => (
      <a
        key={id}
        href={`#${evidenceAnchor(id)}`}
        onClick={() => revealEvidence(evidenceAnchor(id))}
      >
        {evidence.find((record) => record.id === id)?.label || id}{" "}
      </a>
    ));
  const claims = (items: ResearchClaim[]) =>
    items.map((claim, index) => (
      <article key={`${claim.kind}-${index}`}>
        <p>
          <strong>
            {researchLabel(claim.kind)} · {researchLabel(claim.uncertainty)}
          </strong>
          : {claim.text}
        </p>
        <div>Supporting evidence: {refs(claim.evidenceIds)}</div>
        {claim.contradictoryEvidenceIds.length > 0 && (
          <div>
            Contradictory evidence: {refs(claim.contradictoryEvidenceIds)}
          </div>
        )}
        {claim.numericClaims.map((numeric, number) => (
          <p key={number}>
            <a
              href={`#${evidenceAnchor(numeric.evidenceId)}`}
              onClick={() => revealEvidence(evidenceAnchor(numeric.evidenceId))}
            >
              {numeric.path.join(" → ")}
            </a>
            :{" "}
            {deterministicValue(
              evidence.find((record) => record.id === numeric.evidenceId),
              numeric.path,
            )}{" "}
            <small>· stored deterministic value</small>
          </p>
        ))}
      </article>
    ));
  const review = (title: string, item: CriticalReview | null) =>
    item && (
      <section>
        <h4>
          {title} · {item.verdict}
        </h4>
        {item.findings.map((finding, index) => (
          <article key={index}>
            <strong>
              {researchLabel(finding.severity)}: {finding.challengedClaim}
            </strong>
            <p>{finding.explanation}</p>
            <p>{finding.requiredCorrection}</p>
            {refs(finding.evidenceIds)}
          </article>
        ))}
        <ul>
          {item.limitations.map((text, index) => (
            <li key={index}>{text}</li>
          ))}
        </ul>
      </section>
    );
  return (
    <section aria-label="AI historical research" className="qt-ai-research">
      <h3>AI Research · evidence-grounded historical interpretation</h3>
      <p>
        Interpretations remain hypotheses. Approval means research review
        passed; it does not establish a forecast or authorize a financial
        decision. No model call runs automatically when candles close.
      </p>
      <p>
        Selected snapshot: {snapshot.snapshot.symbol} ·{" "}
        {researchTimestamp(snapshot.snapshot.observation_at)} ·{" "}
        {snapshot.snapshot.higher_timeframe}/{snapshot.snapshot.lower_timeframe}
      </p>
      {state.message && <p role="alert">{state.message}</p>}
      {!state.availability && (
        <p role="status">Loading AI research availability…</p>
      )}
      {state.availability && !state.availability.available && (
        <p className="qt-notice">
          {state.availability.reason} Saved assessments remain inspectable.
        </p>
      )}
      <div className="qt-intelligence-controls">
        <label>
          Research mode
          <select
            value={state.mode}
            disabled={state.busy}
            onChange={(event) =>
              state.setMode(event.target.value as "as_of" | "retrospective")
            }
          >
            <option value="as_of">Historical as-of · no future outcomes</option>
            <option value="retrospective">
              Retrospective · explicitly includes hindsight
            </option>
          </select>
        </label>
        <label>
          Execution mode
          <select
            value={state.executionMode}
            disabled={state.busy}
            onChange={(event) =>
              state.setExecutionMode(
                event.target.value as "compact" | "detailed",
              )
            }
          >
            <option value="compact">Compact · grouped specialists</option>
            <option value="detailed">Detailed · separate specialists</option>
          </select>
        </label>
        {state.mode === "retrospective" && (
          <label>
            Evidence cutoff (UTC)
            <input
              type="datetime-local"
              value={state.cutoff}
              onChange={(event) => state.setCutoff(event.target.value)}
            />
          </label>
        )}
        <label>
          Historical experiment (optional)
          <select
            value={state.experiment}
            disabled={state.busy}
            onChange={(event) => state.setExperiment(event.target.value)}
          >
            <option value="">Discover compatible completed research</option>
            {state.experiment &&
              !state.experimentOptions.some(
                (item) => item.id === state.experiment,
              ) && (
                <option value={state.experiment}>
                  Selected historical experiment
                </option>
              )}
            {state.experimentOptions.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} · {researchLabel(item.status)}
              </option>
            ))}
          </select>
          <small>
            Compatibility and temporal eligibility are checked at the assessment
            cutoff.
          </small>
        </label>
        <button
          disabled={
            state.busy ||
            !state.availability?.available ||
            activeAssessment(run)
          }
          onClick={() => void state.submit()}
        >
          Request research assessment
        </button>
        {run && !activeAssessment(run) && (
          <button
            disabled={state.busy || !state.availability?.available}
            onClick={() => void state.submit(true)}
          >
            Reassess explicitly
          </button>
        )}
        {activeAssessment(run) && (
          <button
            disabled={state.busy}
            onClick={() => void state.action("cancel")}
          >
            Cancel assessment
          </button>
        )}
        {run?.status === "failed" && run.usage.length === 0 && (
          <button
            disabled={state.busy || !state.availability?.available}
            onClick={() => void state.action("retry")}
          >
            Retry before provider invocation
          </button>
        )}
      </div>
      {state.history.length > 0 && (
        <label>
          Saved AI assessments
          <select
            value={run?.id || ""}
            disabled={state.busy}
            onChange={(event) =>
              state.setSelected(
                state.history.find((item) => item.id === event.target.value) ||
                  null,
              )
            }
          >
            {state.history.map((item) => (
              <option key={item.id} value={item.id}>
                {researchTimestamp(item.createdAt)} · {item.context.mode} ·{" "}
                {item.status}
              </option>
            ))}
          </select>
        </label>
      )}
      {run && (
        <>
          <p role="status">
            Assessment {researchLabel(run.status)} · stage{" "}
            {researchLabel(run.stage)}
          </p>
          <p>
            Mode: {researchLabel(run.context.mode)} · observation{" "}
            {researchTimestamp(run.context.observationAt)} · evidence cutoff{" "}
            {researchTimestamp(run.context.evidenceCutoff)}
          </p>
          {run.deadlineAt && (
            <p>Assessment deadline: {researchTimestamp(run.deadlineAt)}</p>
          )}
          <p>
            Historical timeframe quality:{" "}
            {Object.entries(run.context.quality)
              .map(([key, value]) => `${key}: ${value}`)
              .join(" · ")}
          </p>
          {run.errorMessage && (
            <p role="alert">
              {run.errorMessage} ({run.errorCode})
            </p>
          )}
          <h4>Historical research availability</h4>
          {run.context.historicalFindings.map((finding, index) => (
            <p key={index}>
              {finding.experimentId || "No selected experiment"}:{" "}
              {researchLabel(finding.status)}. {finding.limitations.join(" ")}
              {refs(finding.evidenceIds)}
            </p>
          ))}
          <div className="qt-intelligence-grid">
            {run.specialists.map((specialist) => (
              <section key={specialist.role}>
                <h4>{researchLabel(specialist.role)}</h4>
                {claims(specialist.observations)}
                {specialist.disagreements.length > 0 && (
                  <h5>Indicator or evidence disagreements</h5>
                )}
                {claims(specialist.disagreements)}
                <p>{specialist.unresolvedQuestions.join(" ")}</p>
                <ul>
                  {specialist.limitations.map((text, index) => (
                    <li key={index}>{text}</li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
          {run.status === "completed" && run.assessment && (
            <section aria-label="Reviewed research conclusions">
              <h4>Reviewed research assessment</h4>
              <p>{run.assessment.summary}</p>
              <h5>Higher-timeframe interpretation</h5>
              {claims(run.assessment.higherTimeframe)}
              <h5>Lower-timeframe interpretation</h5>
              {claims(run.assessment.lowerTimeframe)}
              <h5>Confirmed observations</h5>
              {claims(run.assessment.confirmedObservations)}
              <h5>Relationships between observations</h5>
              {claims(run.assessment.keyRelationships)}
              <h5>Competing explanations · unconfirmed</h5>
              {run.assessment.hypotheses.map((hypothesis, index) => (
                <article key={index}>
                  {claims([hypothesis.description])}
                  <p>Alternatives: {hypothesis.alternatives.join(" ")}</p>
                  <p>
                    Missing evidence: {hypothesis.missingEvidence.join(" ")}
                  </p>
                  <p>{hypothesis.limitations.join(" ")}</p>
                </article>
              ))}
              <p>
                Unresolved questions:{" "}
                {run.assessment.unresolvedQuestions.join(" ")}
              </p>
              <ul>
                {run.assessment.limitations.map((text, index) => (
                  <li key={index}>{text}</li>
                ))}
              </ul>
            </section>
          )}
          {run.status !== "completed" && (
            <p>
              No successfully reviewed final conclusion is available for this
              assessment.
            </p>
          )}
          {review("Contrarian findings", run.contrarian)}
          {review("Independent evidence review", run.reviewer)}
          {run.validation && (
            <p>
              Deterministic validation:{" "}
              {run.validation.valid ? "passed" : "blocked"}.{" "}
              {run.validation.errors.join("; ")}
            </p>
          )}
          <details>
            <summary>
              Evidence inspection · original observation and subsequent outcomes
              remain separate
            </summary>
            {evidence.map((record) => (
              <details key={record.id} id={evidenceAnchor(record.id)}>
                <summary>
                  {record.phase === "subsequent"
                    ? "HINDSIGHT · "
                    : "AS OBSERVED · "}
                  {record.label}
                </summary>
                <p>
                  {record.id} · artifact {record.artifactId} · {record.path} ·
                  available {researchTimestamp(record.availableAt)}
                </p>
                <pre>{JSON.stringify(record.payload, null, 2)}</pre>
              </details>
            ))}
          </details>
          <details>
            <summary>Usage and version metadata</summary>
            <p>
              {run.configuration.model} · {run.configuration.graphVersion} ·{" "}
              {run.configuration.promptVersion} ·{" "}
              {run.configuration.executionMode}
            </p>
            <p>
              {run.usage.length} calls recorded; maximum{" "}
              {run.configuration.maxCalls} calls and{" "}
              {run.configuration.maxTotalTokens} conservatively bounded tokens.
              Unknown usage is unavailable.
            </p>
            {run.usage.map((usage, index) => (
              <p key={index}>
                {usage.role} · revision {usage.revision} · {usage.status} ·
                input {usage.inputTokens ?? "unavailable"} · output{" "}
                {usage.outputTokens ?? "unavailable"} ·{" "}
                {usage.latencyMs ?? "unavailable"} ms
              </p>
            ))}
          </details>
          <h4>Research and statistical limitations</h4>
          <ul>
            {run.context.limitations.map((text, index) => (
              <li key={index}>{text}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
