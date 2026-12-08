import type {
  EvidenceRecord,
  ResearchClaim,
  NumericClaim,
} from "@/lib/ai-research/types";

export const copilotBase = "/research-copilot";
export type Selection = {
  simulationId?: string | null;
  snapshotId: string | null;
  mode: "as_of" | "retrospective";
  evidenceCutoff: string | null;
  experimentId: string | null;
  assessmentId: string | null;
  patternId: string | null;
};
export type Conversation = {
  id: string;
  workspaceId: string;
  userId: string;
  title: string;
  currentContextId: string | null;
  createdAt: string;
  updatedAt: string;
};
export type ContextVersion = {
  id: string;
  conversationId: string;
  ordinal: number;
  createdAt: string;
  context: {
    selection: Selection;
    workspaceId: string;
    symbolId: string | null;
    sourceId: string | null;
    symbol: string | null;
    exchange: string | null;
    marketType: string | null;
    observationAt: string | null;
    evidenceCutoff: string;
    higherTimeframe: string | null;
    lowerTimeframe: string | null;
    configurationVersion: string | null;
  };
};
export type ChartReference = {
  snapshotId: string;
  timeframe: string;
  candleId: string | null;
  timestamp: string;
  availableAt: string;
  patternId: string | null;
};
export type Citation = {
  simulationId?: string | null;
  evidence: EvidenceRecord;
  snapshotId: string | null;
  chartReferences: ChartReference[];
};
export type Education = {
  kind: "general_education";
  concept: string;
  text: string;
};
export type Visual = {
  kind:
    | "indicator_comparison"
    | "sample_summary"
    | "frequency_distribution"
    | "baseline_comparison"
    | "chronological_comparison"
    | "evidence_list"
    | "hypotheses"
    | "reviewer_findings"
    | "statistical_warnings"
    | "historical_cases";
  evidenceIds: string[];
};
export type CopilotResponse = {
  id: string;
  conversationId: string;
  contextId: string;
  intent: string;
  answer: {
    summary: string;
    observations: ResearchClaim[];
    contradictions: ResearchClaim[];
    education: Education[];
    limitations: string[];
    unresolvedQuestions: string[];
    visualizations: Visual[];
  };
  citations: Citation[];
  snapshotIds: string[];
  experimentIds: string[];
  assessmentIds: string[];
  numericReferences: NumericClaim[];
  mode: "as_of" | "retrospective";
  evidenceCutoff: string;
  researchLimitations: string[];
  promptVersion: string;
  completionStatus: string;
  validation: { valid: boolean; errors: string[] };
};
export type Message = {
  id: string;
  conversationId: string;
  contextId: string;
  ordinal: number;
  replyToId: string | null;
  retryOfId: string | null;
  role: "user" | "assistant";
  text: string | null;
  status:
    | "queued"
    | "running"
    | "completed"
    | "blocked"
    | "failed"
    | "cancelled"
    | "incomplete";
  stage: string;
  response: CopilotResponse | null;
  errorCode: string | null;
  errorMessage: string | null;
  createdAt: string;
  deadlineAt: string | null;
  usage: {
    stage: string;
    status: string;
    inputTokens: number | null;
    outputTokens: number | null;
    latencyMs: number | null;
    model: string;
  }[];
};
export type Progress = {
  id: string;
  event: string;
  messageId: string;
  status: string;
  stage: string;
  createdAt: string;
};
export type Preferences = {
  explanationDepth: "brief" | "standard" | "detailed";
  terminology: "plain" | "technical";
  presentation: "narrative" | "structured";
  higherTimeframe: string;
  lowerTimeframe: string;
  detailedLimitations: boolean;
};
export type Availability = {
  available: boolean;
  reason: string | null;
  canGenerate: boolean;
  maxMessageChars: number;
  tools: string[];
};
export const isActive = (message: Message) =>
  ["queued", "running"].includes(message.status);
export const defaultPreferences: Preferences = {
  explanationDepth: "standard",
  terminology: "plain",
  presentation: "structured",
  higherTimeframe: "1h",
  lowerTimeframe: "5m",
  detailedLimitations: true,
};
