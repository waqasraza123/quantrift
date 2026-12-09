from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.core.schemas import ApiSchema

GRAPH_VERSION = "research_graph_v1"
CONFIGURATION_VERSION = "research_agents_v1"
PROMPT_VERSION = "research_prompts_v1"
QUEUE_NAME = "research_assessments"
ResearchText = Annotated[str, Field(min_length=1, max_length=1000)]
EvidenceArtifactType = Literal[
    "research_digest",
    "research_discovery",
    "snapshot",
    "snapshot_evidence",
    "pattern",
    "experiment",
    "outcome",
    "historical_case",
    "simulation",
    "virtual_portfolio",
    "equity_curve",
    "simulated_transaction",
    "hypothetical_decision",
    "simulation_review",
    "assessment",
    "specialist",
    "review",
]
HistoricalEvidenceStatus = Literal[
    "AVAILABLE",
    "INSUFFICIENT_SAMPLE",
    "INCOMPATIBLE_RESEARCH",
    "TEMPORALLY_UNAVAILABLE",
    "RESEARCH_NOT_FOUND",
]
TERMINAL_STATUSES = {"completed", "insufficient_evidence", "blocked", "failed", "cancelled"}


class Contract(ApiSchema):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ResearchMode(StrEnum):
    AS_OF = "as_of"
    RETROSPECTIVE = "retrospective"


class AgentRole(StrEnum):
    STRUCTURE = "structure"
    MOMENTUM = "momentum"
    VOLUME = "volume_volatility"
    STATISTICS = "statistics"
    COMPACT = "specialists"
    CHIEF = "chief"
    CONTRARIAN = "contrarian"
    REVIEWER = "reviewer"


class AssessmentRequest(Contract):
    workspace_id: UUID
    snapshot_id: UUID
    request_id: UUID
    mode: ResearchMode = ResearchMode.AS_OF
    execution_mode: Literal["compact", "detailed"] = "compact"
    experiment_ids: tuple[UUID, ...] = Field(default=(), max_length=3)
    evidence_cutoff: datetime | None = None
    reassessment_of: UUID | None = None

    @field_validator("evidence_cutoff")
    @classmethod
    def normalize_cutoff(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Evidence cutoff must include a UTC offset")
        return value.astimezone(UTC) if value is not None else None

    @field_validator("experiment_ids")
    @classmethod
    def stable_experiment_selection(cls, value: tuple[UUID, ...]) -> tuple[UUID, ...]:
        return tuple(sorted(value, key=str))

    @model_validator(mode="after")
    def valid_cutoff(self) -> "AssessmentRequest":
        if len(set(self.experiment_ids)) != len(self.experiment_ids):
            raise ValueError("Historical experiment identifiers must be distinct")
        return self


class EvidenceRecord(Contract):
    id: str
    artifact_type: EvidenceArtifactType
    artifact_id: UUID
    path: str
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    available_at: datetime
    phase: Literal["contemporaneous", "subsequent"]
    label: str
    payload: dict[str, object]


class HistoricalFinding(Contract):
    experiment_id: UUID | None
    status: HistoricalEvidenceStatus
    evidence_ids: tuple[str, ...] = ()
    limitations: tuple[ResearchText, ...] = ()


class ResearchContext(Contract):
    workspace_id: UUID
    snapshot_id: UUID
    symbol_id: UUID
    source_id: UUID
    symbol: str
    exchange: str
    market_type: str
    observation_at: datetime
    evidence_cutoff: datetime
    mode: ResearchMode
    higher_timeframe: str
    lower_timeframe: str
    quality: dict[str, str]
    snapshot_engine_version: str
    snapshot_configuration_version: str
    evidence: tuple[EvidenceRecord, ...]
    historical_findings: tuple[HistoricalFinding, ...]
    limitations: tuple[ResearchText, ...]
    context_version: str = "research_context_v1"


class NumericClaim(Contract):
    evidence_id: str = Field(min_length=1, max_length=250)
    path: tuple[str, ...] = Field(min_length=1, max_length=20)
    value: Decimal


class Claim(Contract):
    kind: Literal["observation", "interpretation", "hypothesis", "historical", "hindsight"]
    text: str = Field(min_length=1, max_length=1000)
    evidence_ids: tuple[str, ...] = Field(min_length=1, max_length=12)
    contradictory_evidence_ids: tuple[str, ...] = Field(default=(), max_length=12)
    numeric_claims: tuple[NumericClaim, ...] = Field(default=(), max_length=12)
    uncertainty: Literal["observed", "possible", "unresolved"]


class SpecialistFinding(Contract):
    role: Literal["structure", "momentum", "volume_volatility", "statistics"]
    observations: tuple[Claim, ...] = Field(max_length=8)
    disagreements: tuple[Claim, ...] = Field(default=(), max_length=5)
    unresolved_questions: tuple[ResearchText, ...] = Field(default=(), max_length=5)
    limitations: tuple[ResearchText, ...] = Field(min_length=1, max_length=8)


class SpecialistBundle(Contract):
    findings: tuple[SpecialistFinding, ...] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def distinct_roles(self) -> "SpecialistBundle":
        if {item.role for item in self.findings} != {
            "structure",
            "momentum",
            "volume_volatility",
            "statistics",
        }:
            raise ValueError("Every specialist responsibility must be represented once")
        return self


class Hypothesis(Contract):
    description: Claim
    alternatives: tuple[ResearchText, ...] = Field(min_length=1, max_length=5)
    missing_evidence: tuple[ResearchText, ...] = Field(min_length=1, max_length=5)
    limitations: tuple[ResearchText, ...] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unconfirmed(self) -> "Hypothesis":
        if self.description.kind != "hypothesis" or self.description.uncertainty == "observed":
            raise ValueError("Explanatory hypotheses must remain unconfirmed")
        return self


class Consolidation(Contract):
    summary: str = Field(min_length=1, max_length=1800)
    higher_timeframe: tuple[Claim, ...] = Field(max_length=6)
    lower_timeframe: tuple[Claim, ...] = Field(max_length=6)
    confirmed_observations: tuple[Claim, ...] = Field(max_length=10)
    key_relationships: tuple[Claim, ...] = Field(max_length=8)
    hypotheses: tuple[Hypothesis, ...] = Field(min_length=2, max_length=4)
    unresolved_questions: tuple[ResearchText, ...] = Field(min_length=1, max_length=8)
    limitations: tuple[ResearchText, ...] = Field(min_length=1, max_length=10)


class ReviewFinding(Contract):
    severity: Literal["information", "correction", "blocking"]
    challenged_claim: str = Field(min_length=1, max_length=1000)
    explanation: str = Field(min_length=1, max_length=1000)
    evidence_ids: tuple[str, ...] = Field(default=(), max_length=12)
    required_correction: str = Field(max_length=1000)


class CriticalReview(Contract):
    verdict: Literal["APPROVED", "REVISION_REQUIRED", "INSUFFICIENT_EVIDENCE", "BLOCKED"]
    findings: tuple[ReviewFinding, ...] = Field(max_length=10)
    limitations: tuple[ResearchText, ...] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def consistent_verdict(self) -> "CriticalReview":
        if self.verdict == "APPROVED" and any(
            item.severity != "information" for item in self.findings
        ):
            raise ValueError("Unresolved corrections prevent approval")
        return self


class ValidationResult(Contract):
    valid: bool
    errors: tuple[str, ...]
    checks: tuple[str, ...] = (
        "identity",
        "scope",
        "temporal",
        "numeric_references",
        "numeric_prose",
        "research_boundary",
        "hypothesis_uncertainty",
    )


class ContextSelection(Contract):
    max_candle_references_per_fact: int = Field(default=12, ge=2, le=100)
    max_swings_per_frame: int = Field(default=8, ge=2, le=24)
    max_patterns_per_frame: int = Field(default=12, ge=1, le=48)
    max_facts_per_frame: int = Field(default=24, ge=4, le=96)
    max_hypotheses_per_frame: int = Field(default=4, ge=1, le=12)
    max_experiments: int = Field(default=3, ge=1, le=3)
    max_horizons: int = Field(default=8, ge=1, le=12)
    max_baseline_strata: int = Field(default=6, ge=1, le=16)
    max_cases_per_experiment: int = Field(default=3, ge=0, le=10)


class AgentConfiguration(Contract):
    version: str = CONFIGURATION_VERSION
    graph_version: str = GRAPH_VERSION
    prompt_version: str = PROMPT_VERSION
    prompt_hashes: dict[str, str]
    prompt_versions: dict[str, str]
    context_selection: ContextSelection = Field(default_factory=ContextSelection)
    provider: str
    model: str
    provider_endpoint_hash: str
    temperature: float = Field(ge=0, le=2)
    execution_mode: Literal["compact", "detailed"]
    max_calls: int = Field(ge=4, le=24)
    max_output_tokens: int = Field(ge=256, le=16384)
    max_total_tokens: int = Field(ge=1000, le=1000000)
    max_context_bytes: int = Field(ge=8000, le=500000)
    specialist_concurrency: int = Field(ge=1, le=4)
    revisions: int = Field(ge=0, le=2)
    deadline_seconds: int = Field(ge=30, le=900)
    call_timeout_seconds: int = Field(ge=1, le=180)
    queue_timeout_seconds: int = Field(ge=30, le=3600)


class RoleUsage(Contract):
    role: str
    revision: int
    status: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    model: str


class HistoricalExperimentOption(Contract):
    id: UUID
    name: ResearchText
    status: Literal["completed", "completed_with_warnings"]


class AssessmentRead(Contract):
    id: UUID
    workspace_id: UUID
    snapshot_id: UUID
    status: Literal[
        "queued", "running", "completed", "insufficient_evidence", "blocked", "failed", "cancelled"
    ]
    stage: str
    context: ResearchContext
    configuration: AgentConfiguration
    specialists: tuple[SpecialistFinding, ...]
    assessment: Consolidation | None
    contrarian: CriticalReview | None
    reviewer: CriticalReview | None
    validation: ValidationResult | None
    usage: tuple[RoleUsage, ...]
    revision: int
    deadline_at: datetime
    total_latency_ms: int | None
    validation_failures: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
