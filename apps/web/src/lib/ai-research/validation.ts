import type { Assessment } from "./types";

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
const nullableText = (value: unknown) =>
  value === null || typeof value === "string";
const arrayOf = (value: unknown, predicate: (item: unknown) => boolean) =>
  Array.isArray(value) && value.every(predicate);

function claim(value: unknown): boolean {
  return (
    record(value) &&
    typeof value.text === "string" &&
    typeof value.kind === "string" &&
    typeof value.uncertainty === "string" &&
    strings(value.evidenceIds) &&
    strings(value.contradictoryEvidenceIds) &&
    arrayOf(
      value.numericClaims,
      (numeric) =>
        record(numeric) &&
        typeof numeric.evidenceId === "string" &&
        strings(numeric.path) &&
        (typeof numeric.value === "string" ||
          typeof numeric.value === "number"),
    )
  );
}

function review(value: unknown): boolean {
  return (
    value === null ||
    (record(value) &&
      typeof value.verdict === "string" &&
      strings(value.limitations) &&
      arrayOf(
        value.findings,
        (item) =>
          record(item) &&
          typeof item.severity === "string" &&
          typeof item.challengedClaim === "string" &&
          typeof item.explanation === "string" &&
          typeof item.requiredCorrection === "string" &&
          strings(item.evidenceIds),
      ))
  );
}

function consolidation(value: unknown): boolean {
  return (
    value === null ||
    (record(value) &&
      typeof value.summary === "string" &&
      [
        value.higherTimeframe,
        value.lowerTimeframe,
        value.confirmedObservations,
        value.keyRelationships,
      ].every((items) => arrayOf(items, claim)) &&
      strings(value.unresolvedQuestions) &&
      strings(value.limitations) &&
      arrayOf(
        value.hypotheses,
        (item) =>
          record(item) &&
          claim(item.description) &&
          strings(item.alternatives) &&
          strings(item.missingEvidence) &&
          strings(item.limitations),
      ))
  );
}

export function isAssessment(value: unknown): value is Assessment {
  if (!record(value) || !record(value.context) || !record(value.configuration))
    return false;
  const context = value.context;
  return (
    typeof value.id === "string" &&
    typeof value.workspaceId === "string" &&
    typeof value.snapshotId === "string" &&
    typeof value.createdAt === "string" &&
    typeof value.stage === "string" &&
    [
      "queued",
      "running",
      "completed",
      "insufficient_evidence",
      "blocked",
      "failed",
      "cancelled",
    ].includes(String(value.status)) &&
    [
      context.symbol,
      context.snapshotId,
      context.observationAt,
      context.evidenceCutoff,
      context.higherTimeframe,
      context.lowerTimeframe,
    ].every((item) => typeof item === "string") &&
    ["as_of", "retrospective"].includes(String(context.mode)) &&
    record(context.quality) &&
    Object.values(context.quality).every((item) => typeof item === "string") &&
    strings(context.limitations) &&
    arrayOf(
      context.evidence,
      (item) =>
        record(item) &&
        typeof item.id === "string" &&
        typeof item.artifactId === "string" &&
        typeof item.path === "string" &&
        typeof item.label === "string" &&
        typeof item.availableAt === "string" &&
        ["contemporaneous", "subsequent"].includes(String(item.phase)) &&
        record(item.payload),
    ) &&
    arrayOf(
      context.historicalFindings,
      (item) =>
        record(item) &&
        nullableText(item.experimentId) &&
        typeof item.status === "string" &&
        strings(item.evidenceIds) &&
        strings(item.limitations),
    ) &&
    arrayOf(
      value.specialists,
      (item) =>
        record(item) &&
        typeof item.role === "string" &&
        arrayOf(item.observations, claim) &&
        arrayOf(item.disagreements, claim) &&
        strings(item.unresolvedQuestions) &&
        strings(item.limitations),
    ) &&
    [
      value.configuration.executionMode,
      value.configuration.model,
      value.configuration.version,
      value.configuration.graphVersion,
      value.configuration.promptVersion,
    ].every((item) => typeof item === "string") &&
    typeof value.configuration.maxCalls === "number" &&
    typeof value.configuration.maxTotalTokens === "number" &&
    arrayOf(
      value.usage,
      (item) =>
        record(item) &&
        typeof item.role === "string" &&
        typeof item.revision === "number" &&
        typeof item.status === "string" &&
        typeof item.model === "string",
    ) &&
    consolidation(value.assessment) &&
    review(value.contrarian) &&
    review(value.reviewer) &&
    (value.validation === null ||
      (record(value.validation) &&
        typeof value.validation.valid === "boolean" &&
        strings(value.validation.errors) &&
        strings(value.validation.checks))) &&
    nullableText(value.errorCode) &&
    nullableText(value.errorMessage)
  );
}
