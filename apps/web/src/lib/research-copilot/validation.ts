import type { Message } from "./types";

const object = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === "object" && !Array.isArray(value);
const timestamp = (value: unknown): value is string =>
  typeof value === "string" && Number.isFinite(Date.parse(value));
const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
const validClaim = (value: unknown): boolean =>
  object(value) &&
  typeof value.text === "string" &&
  [
    "observation",
    "interpretation",
    "hypothesis",
    "historical",
    "hindsight",
  ].includes(String(value.kind)) &&
  strings(value.evidenceIds) &&
  strings(value.contradictoryEvidenceIds) &&
  Array.isArray(value.numericClaims) &&
  value.numericClaims.every(
    (item) =>
      object(item) && typeof item.evidenceId === "string" && strings(item.path),
  );
export function validMessage(value: unknown): value is Message {
  if (
    !object(value) ||
    typeof value.id !== "string" ||
    typeof value.conversationId !== "string" ||
    typeof value.contextId !== "string" ||
    typeof value.ordinal !== "number" ||
    !timestamp(value.createdAt) ||
    !["user", "assistant"].includes(String(value.role)) ||
    ![
      "queued",
      "running",
      "completed",
      "blocked",
      "failed",
      "cancelled",
      "incomplete",
    ].includes(String(value.status)) ||
    !Array.isArray(value.usage)
  )
    return false;
  if (value.response === null)
    return value.status !== "completed" || value.role === "user";
  if (
    value.status !== "completed" ||
    !object(value.response) ||
    !object(value.response.answer) ||
    !object(value.response.validation) ||
    value.response.validation.valid !== true ||
    value.response.id !== value.id ||
    value.response.conversationId !== value.conversationId ||
    value.response.contextId !== value.contextId ||
    !timestamp(value.response.evidenceCutoff) ||
    !["as_of", "retrospective"].includes(String(value.response.mode))
  )
    return false;
  const answer = value.response.answer;
  if (
    typeof answer.summary !== "string" ||
    !strings(value.response.researchLimitations) ||
    !strings(answer.limitations) ||
    !strings(answer.unresolvedQuestions) ||
    !Array.isArray(answer.observations) ||
    !answer.observations.every(validClaim) ||
    !Array.isArray(answer.contradictions) ||
    !answer.contradictions.every(validClaim) ||
    !Array.isArray(answer.education) ||
    !answer.education.every(
      (item) =>
        object(item) &&
        item.kind === "general_education" &&
        typeof item.text === "string",
    ) ||
    !Array.isArray(answer.visualizations) ||
    !answer.visualizations.every(
      (item) =>
        object(item) &&
        typeof item.kind === "string" &&
        strings(item.evidenceIds),
    )
  )
    return false;
  if (
    !Array.isArray(value.response.citations) ||
    !value.response.citations.every(
      (citation) =>
        object(citation) &&
        (typeof citation.snapshotId === "string" ||
          (citation.snapshotId === null &&
            typeof citation.simulationId === "string")) &&
        object(citation.evidence) &&
        typeof citation.evidence.id === "string" &&
        object(citation.evidence.payload) &&
        typeof citation.evidence.label === "string" &&
        Array.isArray(citation.chartReferences) &&
        citation.chartReferences.every(
          (reference) =>
            object(reference) &&
            typeof reference.snapshotId === "string" &&
            timestamp(reference.timestamp) &&
            typeof reference.timeframe === "string",
        ),
    )
  )
    return false;
  const identifiers = new Set(
    value.response.citations.map((citation) =>
      String((citation as { evidence: { id: string } }).evidence.id),
    ),
  );
  return [...answer.observations, ...answer.contradictions].every((claim) =>
    [...claim.evidenceIds, ...claim.contradictoryEvidenceIds].every(
      (id: string) => identifiers.has(id),
    ),
  );
}
