export const assessmentBase = "/market-research/assessments";
export type EvidenceRecord = {
  id: string;
  artifactType:
    | "research_digest"
    | "research_discovery"
    | "snapshot"
    | "snapshot_evidence"
    | "pattern"
    | "experiment"
    | "outcome"
    | "historical_case"
    | "assessment"
    | "specialist"
    | "review"
    | "simulation"
    | "virtual_portfolio"
    | "equity_curve"
    | "simulated_transaction"
    | "hypothetical_decision"
    | "simulation_review";
  artifactId: string;
  path: string;
  label: string;
  availableAt: string;
  phase: "contemporaneous" | "subsequent";
  payload: Record<string, unknown>;
};
export type NumericClaim = {
  evidenceId: string;
  path: string[];
  value: string;
};
export type ResearchClaim = {
  kind: string;
  text: string;
  uncertainty: string;
  evidenceIds: string[];
  contradictoryEvidenceIds: string[];
  numericClaims: NumericClaim[];
};
export type SpecialistFinding = {
  role: string;
  observations: ResearchClaim[];
  disagreements: ResearchClaim[];
  unresolvedQuestions: string[];
  limitations: string[];
};
export type CriticalReview = {
  verdict: string;
  findings: {
    severity: string;
    challengedClaim: string;
    explanation: string;
    evidenceIds: string[];
    requiredCorrection: string;
  }[];
  limitations: string[];
};
export type Assessment = {
  id: string;
  workspaceId: string;
  snapshotId: string;
  status:
    | "queued"
    | "running"
    | "completed"
    | "insufficient_evidence"
    | "blocked"
    | "failed"
    | "cancelled";
  stage: string;
  deadlineAt?: string;
  totalLatencyMs?: number | null;
  validationFailures?: number;
  context: {
    symbol: string;
    snapshotId: string;
    observationAt: string;
    evidenceCutoff: string;
    mode: "as_of" | "retrospective";
    higherTimeframe: string;
    lowerTimeframe: string;
    quality: Record<string, string>;
    evidence: EvidenceRecord[];
    historicalFindings: {
      experimentId: string | null;
      status: string;
      evidenceIds: string[];
      limitations: string[];
    }[];
    limitations: string[];
  };
  configuration: {
    executionMode: string;
    model: string;
    version: string;
    graphVersion: string;
    promptVersion: string;
    maxCalls: number;
    maxTotalTokens: number;
  };
  specialists: SpecialistFinding[];
  assessment: {
    summary: string;
    higherTimeframe: ResearchClaim[];
    lowerTimeframe: ResearchClaim[];
    confirmedObservations: ResearchClaim[];
    keyRelationships: ResearchClaim[];
    hypotheses: {
      description: ResearchClaim;
      alternatives: string[];
      missingEvidence: string[];
      limitations: string[];
    }[];
    unresolvedQuestions: string[];
    limitations: string[];
  } | null;
  contrarian: CriticalReview | null;
  reviewer: CriticalReview | null;
  validation: { valid: boolean; errors: string[]; checks: string[] } | null;
  usage: {
    role: string;
    revision: number;
    status: string;
    inputTokens: number | null;
    outputTokens: number | null;
    latencyMs: number | null;
    model: string;
  }[];
  errorCode: string | null;
  errorMessage: string | null;
  createdAt: string;
};
export type ResearchAvailability = {
  available: boolean;
  reason: string | null;
};
export const activeAssessment = (assessment: Assessment | null) =>
  !!assessment && ["queued", "running"].includes(assessment.status);
