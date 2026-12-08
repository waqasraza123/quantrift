import { useId } from "react";
import type {
  CopilotResponse as Response,
  Citation,
} from "@/lib/research-copilot/types";
import type { ResearchClaim } from "@/lib/ai-research/types";
import {
  researchLabel,
  researchTimestamp,
} from "@/lib/market-research/presentation";
import { CopilotMarkdown } from "./CopilotMarkdown";

function valueAt(value: unknown, path: string[]): string {
  for (const part of path) {
    if (value === null || typeof value !== "object") return "Unavailable";
    if (Array.isArray(value)) value = value[Number(part)];
    else value = (value as Record<string, unknown>)[part];
  }
  return typeof value === "number" || typeof value === "string"
    ? String(value)
    : "Unavailable";
}
const record = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
const printable = (value: unknown) =>
  value === null || value === undefined
    ? "Unavailable"
    : typeof value === "string" || typeof value === "number"
      ? String(value)
      : "See original evidence";

function ResearchVisual({
  kind,
  citation,
}: {
  kind: string;
  citation: Citation;
}) {
  const payload = citation.evidence.payload;
  if (
    [
      "sample_summary",
      "frequency_distribution",
      "baseline_comparison",
      "chronological_comparison",
    ].includes(kind)
  ) {
    const cohort = record(payload.cohort);
    const frequencies = record(cohort.frequencies);
    return (
      <section aria-label={researchLabel(kind)}>
        <h5>{researchLabel(kind)} · historical observations</h5>
        <p>
          Stored population:{" "}
          {JSON.stringify(cohort.dimensions ?? "Unavailable")} · horizon{" "}
          {printable(cohort.horizonMinutes)} minutes · dataset{" "}
          {printable(payload.datasetIdentity)}
        </p>
        <p>
          Eligible outcomes: {printable(cohort.eligibleOutcomeCount)} · missing:{" "}
          {printable(cohort.missingOutcomeCount)} · sample:{" "}
          {printable(cohort.sampleQuality)}
        </p>
        <table>
          <thead>
            <tr>
              <th>Recorded outcome</th>
              <th>Observed successes / denominator</th>
              <th>Historical frequency</th>
              <th>Nominal interval</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(frequencies).map(([name, raw]) => {
              const frequency = record(raw),
                interval = record(frequency.interval);
              return (
                <tr key={name}>
                  <td>{researchLabel(name)}</td>
                  <td>
                    {printable(frequency.successes)} /{" "}
                    {printable(frequency.denominator)}
                  </td>
                  <td>{printable(frequency.frequency)}</td>
                  <td>
                    {interval.lower == null || interval.upper == null
                      ? `Unavailable · ${printable(interval.status)}`
                      : `${printable(interval.lower)} – ${printable(interval.upper)} (${printable(interval.level)})`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p>
          Fractions and intervals are copied from stored research. Historical
          frequencies are not forecasts; nominal intervals do not resolve
          selection bias or dependent observations.
        </p>
        {kind === "baseline_comparison" && (
          <details open>
            <summary>Stored matched baselines</summary>
            <pre>{JSON.stringify(payload.baselineComparisons, null, 2)}</pre>
          </details>
        )}
        {kind === "chronological_comparison" && (
          <details open>
            <summary>Stored chronological stability</summary>
            <pre>
              {JSON.stringify(
                {
                  partitions: cohort.partitions,
                  stability: cohort.temporalStability,
                },
                null,
                2,
              )}
            </pre>
          </details>
        )}
      </section>
    );
  }
  if (kind === "indicator_comparison")
    return (
      <section aria-label="Indicator comparison">
        <h5>Stored indicator observations · {citation.evidence.label}</h5>
        <table>
          <thead>
            <tr>
              <th>Measurement</th>
              <th>Authoritative values</th>
            </tr>
          </thead>
          <tbody>
            {["rsi", "macd", "ppo", "volume", "deviations", "structure"].map(
              (key) => (
                <tr key={key}>
                  <td>{key.toUpperCase()}</td>
                  <td>
                    <pre>{JSON.stringify(payload[key] ?? null, null, 2)}</pre>
                  </td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </section>
    );
  return (
    <details>
      <summary>
        {researchLabel(kind)} · {citation.evidence.label}
      </summary>
      <pre>{JSON.stringify(payload, null, 2)}</pre>
    </details>
  );
}

export function CopilotResponse({
  response,
  onCitation,
}: {
  response: Response;
  onCitation: (citation: Citation) => void;
}) {
  const prefix = useId();
  const evidence = new Map(
    response.citations.map((citation) => [citation.evidence.id, citation]),
  );
  const openEvidence = (id: string) => {
    const element = document.getElementById(`${prefix}-${id}`);
    if (element instanceof HTMLDetailsElement) element.open = true;
    element?.scrollIntoView({ block: "nearest" });
  };
  const show = (items: ResearchClaim[]) =>
    items.map((claim, index) => (
      <article key={index}>
        <strong>
          {researchLabel(claim.kind)} · {researchLabel(claim.uncertainty)}
        </strong>
        <CopilotMarkdown text={claim.text} />
        <div>
          Supporting evidence:{" "}
          {claim.evidenceIds.map((id) => (
            <button
              key={id}
              onClick={() => {
                openEvidence(id);
              }}
            >
              {evidence.get(id)?.evidence.label || id}
            </button>
          ))}
        </div>
        {claim.contradictoryEvidenceIds.length > 0 && (
          <div>
            Contradictory evidence:{" "}
            {claim.contradictoryEvidenceIds.map((id) => (
              <button key={id} onClick={() => openEvidence(id)}>
                {evidence.get(id)?.evidence.label || id}
              </button>
            ))}
          </div>
        )}
        {claim.numericClaims.map((numeric, item) => (
          <p key={item}>
            <code>{numeric.path.join(" → ")}</code>:{" "}
            {valueAt(
              evidence.get(numeric.evidenceId)?.evidence.payload,
              numeric.path,
            )}{" "}
            <small>· stored deterministic value</small>
          </p>
        ))}
      </article>
    ));
  return (
    <div
      className="qt-copilot-response"
      aria-label="Validated copilot response"
    >
      <p className="qt-notice">
        {researchLabel(response.mode)} · evidence cutoff{" "}
        {researchTimestamp(response.evidenceCutoff)} ·{" "}
        {researchLabel(response.completionStatus)}
      </p>
      <CopilotMarkdown text={response.answer.summary} />
      {show(response.answer.observations)}
      {response.answer.contradictions.length > 0 && (
        <h5>Contradictory observations</h5>
      )}
      {show(response.answer.contradictions)}
      {response.answer.education.map((education, index) => (
        <section key={index}>
          <strong>
            General education · {researchLabel(education.concept)}
          </strong>
          <p>
            This explains a concept; it is not an additional retrieved market
            observation.
          </p>
          <CopilotMarkdown text={education.text} />
        </section>
      ))}
      {response.citations
        .filter(
          (citation) =>
            citation.evidence.artifactType === "experiment" &&
            !response.answer.visualizations.some(
              (visual) =>
                [
                  "sample_summary",
                  "frequency_distribution",
                  "baseline_comparison",
                  "chronological_comparison",
                ].includes(visual.kind) &&
                visual.evidenceIds.includes(citation.evidence.id),
            ),
        )
        .map((citation) => (
          <ResearchVisual
            key={citation.evidence.id}
            kind="sample_summary"
            citation={citation}
          />
        ))}
      {response.answer.visualizations.map((visual, index) => (
        <section key={index}>
          {visual.evidenceIds.map((id) => {
            const citation = evidence.get(id);
            return citation ? (
              <ResearchVisual key={id} kind={visual.kind} citation={citation} />
            ) : null;
          })}
        </section>
      ))}
      {response.citations.length > 0 && (
        <h5>Evidence and historical chart references</h5>
      )}
      {response.citations.map((citation) => (
        <details
          key={citation.evidence.id}
          id={`${prefix}-${citation.evidence.id}`}
        >
          <summary>
            {citation.evidence.phase === "subsequent"
              ? "HINDSIGHT · "
              : "AS OBSERVED · "}
            {citation.evidence.label}
          </summary>
          <p>
            {citation.evidence.id} · {citation.evidence.path}
          </p>
          <button onClick={() => onCitation(citation)}>
            {citation.simulationId
              ? "Open virtual simulation"
              : "Inspect chart reference"}
          </button>
          <pre>{JSON.stringify(citation.evidence.payload, null, 2)}</pre>
        </details>
      ))}
      <section aria-label="Research limitations">
        <h5>Limitations and uncertainty</h5>
        <ul>
          {[
            ...new Set([
              ...response.answer.limitations,
              ...response.researchLimitations,
            ]),
          ].map((text, index) => (
            <li key={index}>{text}</li>
          ))}
        </ul>
        {response.answer.unresolvedQuestions.map((text, index) => (
          <p key={index}>Unresolved: {text}</p>
        ))}
      </section>
    </div>
  );
}
