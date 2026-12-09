from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.modules.ai_research.schemas import (
    Claim,
    Contract,
    EvidenceRecord,
    NumericClaim,
    ResearchMode,
    ResearchText,
    ValidationResult,
)
from app.modules.candles.timeframes import Timeframe, timeframe_duration

COPILOT_VERSION = "research_copilot_v1"
PROMPT_VERSION = "copilot_prompts_v1"
QUEUE_NAME = "research_copilot"
TERMINAL = {"completed", "blocked", "failed", "cancelled", "incomplete"}


class Intent(StrEnum):
    MARKET = "market_explanation"
    TIMEFRAMES = "timeframe_comparison"
    INDICATORS = "indicator_explanation"
    PATTERNS = "pattern_explanation"
    HISTORY = "historical_research"
    CASES = "historical_case_comparison"
    ASSESSMENT = "assessment_explanation"
    CONTRADICTIONS = "contradictory_evidence"
    RETROSPECTIVE = "retrospective_analysis"
    LIMITATIONS = "research_limitations"
    EDUCATION = "general_education"
    UNSUPPORTED = "unsupported"
    SIMULATION = "historical_simulation_reflection"


class ToolName(StrEnum):
    SCANNER_OBSERVATIONS = "get_historical_scanner_observations"
    SCANNER_DIGESTS = "get_historical_scanner_digests"
    NATIVE_DEFINITIONS = "get_native_indicator_definitions"
    NATIVE_READINGS = "get_native_indicator_readings"
    NATIVE_REGIMES = "get_native_historical_regimes"
    NATIVE_ZONES = "get_native_price_zone_evidence"
    NATIVE_STRUCTURE = "get_native_confirmed_observations"
    SNAPSHOT = "get_research_snapshot"
    STRUCTURE = "get_market_structure"
    MOMENTUM = "get_momentum_observations"
    VOLUME = "get_volume_observations"
    PATTERN = "get_pattern_evidence"
    SUMMARY = "get_historical_research_summary"
    EXPERIMENTS = "list_compatible_research_experiments"
    CASES = "get_historical_cases"
    ASSESSMENT = "get_research_assessment"
    SPECIALISTS = "get_specialist_findings"
    CONTRARIAN = "get_contrarian_findings"
    OUTCOMES = "get_research_outcomes"
    COMPARE = "compare_research_snapshots"
    EVIDENCE = "get_evidence_reference"
    SIMULATION = "get_simulation_summary"
    PORTFOLIO = "get_virtual_portfolio"
    EQUITY = "get_historical_equity_curve"
    TRANSACTION = "get_simulated_transaction"
    DECISION = "get_hypothetical_decision"
    REVIEW = "get_decision_review"
    COSTS = "get_simulation_cost_breakdown"
    SIMULATION_COMPARISON = "compare_completed_simulations"


SCANNER_TOOLS = frozenset({ToolName.SCANNER_OBSERVATIONS, ToolName.SCANNER_DIGESTS})

NATIVE_TOOLS = frozenset(
    {
        ToolName.NATIVE_DEFINITIONS,
        ToolName.NATIVE_READINGS,
        ToolName.NATIVE_REGIMES,
        ToolName.NATIVE_ZONES,
        ToolName.NATIVE_STRUCTURE,
    }
)


SIMULATION_TOOLS = frozenset(
    {
        ToolName.SIMULATION,
        ToolName.PORTFOLIO,
        ToolName.EQUITY,
        ToolName.TRANSACTION,
        ToolName.DECISION,
        ToolName.REVIEW,
        ToolName.COSTS,
        ToolName.SIMULATION_COMPARISON,
    }
)
SIMULATION_ARTIFACTS = frozenset(
    {
        "simulation",
        "virtual_portfolio",
        "equity_curve",
        "simulated_transaction",
        "hypothetical_decision",
        "simulation_review",
    }
)


class ToolArguments(Contract):
    discovery_run_id: UUID | None = None
    discovery_observation_id: UUID | None = None
    indicator_id: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]+$"
    )
    indicator_instance_id: UUID | None = None
    simulation_id: UUID | None = None
    other_simulation_id: UUID | None = None
    decision_id: UUID | None = None
    transaction_id: UUID | None = None
    offset: int = Field(default=0, ge=0, le=100000)
    snapshot_id: UUID | None = None
    other_snapshot_id: UUID | None = None
    experiment_id: UUID | None = None
    assessment_id: UUID | None = None
    pattern_id: str | None = Field(default=None, min_length=1, max_length=128)
    evidence_id: str | None = Field(default=None, min_length=1, max_length=250)
    limit: int = Field(default=3, ge=1, le=10)


class ToolRequest(Contract):
    name: ToolName
    arguments: ToolArguments

    @model_validator(mode="after")
    def approved_arguments(self) -> "ToolRequest":
        allowed = {"snapshot_id", "limit", "offset"}
        if self.name in SCANNER_TOOLS:
            allowed.update({"discovery_run_id", "discovery_observation_id"})
        if self.name in NATIVE_TOOLS:
            allowed.update({"indicator_instance_id", "indicator_id"})
        if self.name in SIMULATION_TOOLS:
            allowed.add("simulation_id")
            if self.name == ToolName.SIMULATION_COMPARISON:
                allowed.add("other_simulation_id")
            if self.name in {ToolName.DECISION, ToolName.REVIEW}:
                allowed.add("decision_id")
            if self.name == ToolName.TRANSACTION:
                allowed.add("transaction_id")
        if self.name == ToolName.COMPARE:
            allowed.add("other_snapshot_id")
            if self.arguments.other_snapshot_id is None:
                raise ValueError("Snapshot comparison requires a second explicit snapshot")
        if self.name in {ToolName.SUMMARY, ToolName.CASES, ToolName.EVIDENCE}:
            allowed.add("experiment_id")
        if self.name in {
            ToolName.ASSESSMENT,
            ToolName.SPECIALISTS,
            ToolName.CONTRARIAN,
            ToolName.EVIDENCE,
        }:
            allowed.add("assessment_id")
        if self.name == ToolName.PATTERN:
            allowed.add("pattern_id")
        if self.name == ToolName.EVIDENCE:
            allowed.add("evidence_id")
            if not self.arguments.evidence_id:
                raise ValueError("Evidence lookup requires an exact evidence identifier")
        supplied = {key for key, value in self.arguments.model_dump().items() if value is not None}
        if supplied - allowed:
            raise ValueError("Arguments are not permitted for this read-only tool")
        return self


class ContextSelection(Contract):
    simulation_id: UUID | None = None
    snapshot_id: UUID | None = None
    mode: ResearchMode = ResearchMode.AS_OF
    evidence_cutoff: datetime | None = None
    experiment_id: UUID | None = None
    assessment_id: UUID | None = None
    pattern_id: str | None = Field(default=None, max_length=128)

    @field_validator("evidence_cutoff")
    @classmethod
    def utc_cutoff(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Evidence cutoff must contain a UTC offset")
        return value.astimezone(UTC) if value is not None else None

    @model_validator(mode="after")
    def explicit_scope(self) -> "ContextSelection":
        if self.simulation_id is not None and (
            self.mode != ResearchMode.RETROSPECTIVE or self.evidence_cutoff is None
        ):
            raise ValueError("Simulation reflection requires an explicit retrospective cutoff")
        if self.snapshot_id is None and any(
            (self.experiment_id, self.assessment_id, self.pattern_id)
        ):
            raise ValueError("Select a historical snapshot before selecting research artifacts")
        if (
            self.snapshot_id is not None
            and self.mode == ResearchMode.RETROSPECTIVE
            and self.evidence_cutoff is None
        ):
            raise ValueError("Retrospective research requires an explicit evidence cutoff")
        return self


class ResolvedContext(Contract):
    selection: ContextSelection
    workspace_id: UUID
    symbol_id: UUID | None
    source_id: UUID | None
    symbol: str | None
    exchange: str | None
    market_type: str | None
    observation_at: datetime | None
    evidence_cutoff: datetime
    higher_timeframe: str | None
    lower_timeframe: str | None
    snapshot_engine_version: str | None
    configuration_version: str | None


class Preferences(Contract):
    explanation_depth: Literal["brief", "standard", "detailed"] = "standard"
    terminology: Literal["plain", "technical"] = "plain"
    presentation: Literal["narrative", "structured"] = "structured"
    higher_timeframe: Timeframe = Timeframe.ONE_HOUR
    lower_timeframe: Timeframe = Timeframe.FIVE_MINUTES
    detailed_limitations: bool = True

    @model_validator(mode="after")
    def ordered_timeframes(self) -> "Preferences":
        if timeframe_duration(self.higher_timeframe) <= timeframe_duration(self.lower_timeframe):
            raise ValueError("Higher timeframe must exceed lower timeframe")
        return self


class ConversationCreate(Contract):
    workspace_id: UUID
    request_id: UUID
    title: str = Field(default="Historical research", min_length=1, max_length=120)
    context: ContextSelection = Field(default_factory=ContextSelection)


class ConversationRename(Contract):
    title: str = Field(min_length=1, max_length=120)


class ContextChange(Contract):
    request_id: UUID
    selection: ContextSelection


class MessageSubmit(Contract):
    request_id: UUID
    context_id: UUID
    text: str = Field(min_length=1, max_length=8000)


class MessageRetry(Contract):
    request_id: UUID
    context_id: UUID


class ResearchCandidate(Contract):
    id: UUID
    snapshot_id: UUID | None = None
    label: ResearchText
    observation_at: datetime | None = None
    status: str


class ToolResult(Contract):
    snapshot_id: UUID | None = None
    name: ToolName
    status: Literal[
        "AVAILABLE",
        "NOT_FOUND",
        "INSUFFICIENT_DATA",
        "INCOMPATIBLE",
        "TEMPORALLY_UNAVAILABLE",
        "CLARIFICATION_REQUIRED",
        "BUDGET_EXCEEDED",
    ]
    evidence: tuple[EvidenceRecord, ...] = ()
    findings: tuple[ResearchText, ...] = ()
    candidates: tuple["ResearchCandidate", ...] = ()
    limitations: tuple[ResearchText, ...] = ()


class ToolPlan(Contract):
    intent: Intent
    requests: tuple[ToolRequest, ...] = Field(max_length=10)
    needs_clarification: bool
    clarification: str = Field(max_length=800)


class Education(Contract):
    kind: Literal["general_education"] = "general_education"
    concept: Literal[
        "structure", "rsi", "macd", "ppo", "volume", "volatility", "statistics", "data_quality"
    ]
    text: ResearchText


class VisualRequest(Contract):
    kind: Literal[
        "indicator_comparison",
        "sample_summary",
        "frequency_distribution",
        "baseline_comparison",
        "chronological_comparison",
        "evidence_list",
        "hypotheses",
        "reviewer_findings",
        "statistical_warnings",
        "historical_cases",
    ]
    evidence_ids: tuple[str, ...] = Field(min_length=1, max_length=8)


class ConversationalAnswer(Contract):
    summary: str = Field(min_length=1, max_length=1800)
    observations: tuple[Claim, ...] = Field(max_length=10)
    contradictions: tuple[Claim, ...] = Field(max_length=6)
    education: tuple[Education, ...] = Field(max_length=4)
    limitations: tuple[ResearchText, ...] = Field(min_length=1, max_length=12)
    unresolved_questions: tuple[ResearchText, ...] = Field(max_length=6)
    visualizations: tuple[VisualRequest, ...] = Field(max_length=6)
    additional_requests: tuple[ToolRequest, ...] = Field(max_length=3)


class ChartReference(Contract):
    snapshot_id: UUID
    timeframe: str
    candle_id: UUID | None = None
    timestamp: datetime
    available_at: datetime
    pattern_id: str | None = None


class Citation(Contract):
    evidence: EvidenceRecord
    simulation_id: UUID | None = None
    snapshot_id: UUID | None
    chart_references: tuple[ChartReference, ...] = ()


class CompletedResponse(Contract):
    id: UUID
    conversation_id: UUID
    context_id: UUID
    intent: Intent
    answer: ConversationalAnswer
    citations: tuple[Citation, ...]
    snapshot_ids: tuple[UUID, ...]
    experiment_ids: tuple[UUID, ...]
    assessment_ids: tuple[UUID, ...]
    numeric_references: tuple[NumericClaim, ...]
    mode: ResearchMode
    evidence_cutoff: datetime
    validation: ValidationResult
    prompt_version: str = PROMPT_VERSION
    research_limitations: tuple[ResearchText, ...]
    configuration: "CopilotConfiguration"
    completion_status: Literal["validated", "clarification", "limitation"]


class ConversationRead(Contract):
    id: UUID
    workspace_id: UUID
    user_id: UUID
    title: str
    current_context_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ContextRead(Contract):
    id: UUID
    conversation_id: UUID
    ordinal: int
    context: ResolvedContext
    created_at: datetime


class MessageRead(Contract):
    id: UUID
    conversation_id: UUID
    context_id: UUID
    reply_to_id: UUID | None
    retry_of_id: UUID | None
    ordinal: int
    role: Literal["user", "assistant"]
    text: str | None
    status: Literal[
        "queued", "running", "completed", "blocked", "failed", "cancelled", "incomplete"
    ]
    stage: str
    response: CompletedResponse | None
    error_code: str | None
    error_message: str | None
    configuration: "CopilotConfiguration | None"
    usage: tuple["CallUsage", ...]
    tool_executions: tuple["ToolExecutionRead", ...] = ()
    created_at: datetime
    deadline_at: datetime | None


class CallUsage(Contract):
    stage: str
    status: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    model: str


class ToolExecutionRead(Contract):
    id: UUID
    name: ToolName
    status: str


class CopilotConfiguration(Contract):
    version: str = COPILOT_VERSION
    prompt_version: str = PROMPT_VERSION
    prompt_hash: str
    provider: str
    model: str
    temperature: float
    endpoint_hash: str
    max_model_calls: int
    max_tool_calls: int
    max_context_tokens: int
    max_context_bytes: int
    max_total_tokens: int
    max_output_tokens: int
    deadline_seconds: int
    call_timeout_seconds: int
    queue_timeout_seconds: int
    recent_messages: int
    history_entry_chars: int


class MemorySummary(Contract):
    kind: Literal["conversation_artifact_not_market_evidence"] = (
        "conversation_artifact_not_market_evidence"
    )
    version: str = "copilot_memory_v1"
    context_id: UUID
    mode: ResearchMode
    evidence_cutoff: datetime
    message_ids: tuple[UUID, ...]
    prior_questions: tuple[ResearchText, ...]
    evidence_ids: tuple[str, ...]
    unresolved_questions: tuple[ResearchText, ...]


class ProgressEvent(Contract):
    id: str
    event: Literal[
        "request_accepted",
        "context_resolved",
        "retrieval_started",
        "retrieval_completed",
        "response_generation",
        "validation",
        "completed",
        "failed",
        "cancelled",
    ]
    message_id: UUID
    status: str
    stage: str
    created_at: datetime
