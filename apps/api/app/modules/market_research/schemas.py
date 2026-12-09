from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.core.schemas import ApiSchema
from app.modules.candles.timeframes import normalize_timestamp
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.indicators.native.evidence import NativeObservationEvidence


class ResearchRecord(ApiSchema):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CandleReference(ResearchRecord):
    candle_id: UUID
    timestamp: datetime
    available_at: datetime
    timeframe: str


class ResearchEvidence(ResearchRecord):
    id: str
    kind: Literal["observable", "calculated", "pattern", "contradiction"]
    name: str
    message: str
    references: tuple[CandleReference, ...]
    available_at: datetime
    values: dict[str, Decimal | str | int | None] = Field(default_factory=dict)


class SwingObservation(ResearchRecord):
    id: str
    kind: Literal["high", "low"]
    index: int
    price: Decimal
    occurred_at: datetime
    confirmed_at: datetime | None
    available_at: datetime
    status: Literal["provisional", "confirmed", "invalidated"]
    invalidated_at: datetime | None = None
    candle: CandleReference
    confirmation_candle: CandleReference | None
    relation: str = "UNKNOWN"
    tolerance: Decimal
    indicators: dict[str, Decimal | None] = Field(default_factory=dict)


PatternStatus = Literal["provisional", "confirmed", "invalidated", "expired"]


class PatternObservation(ResearchRecord):
    id: str
    kind: str
    timeframe: str
    oscillator: str | None = None
    side: Literal["high", "low"]
    pivots: tuple[SwingObservation, ...] = ()
    first_observable_at: datetime
    confirmed_at: datetime | None = None
    invalidated_at: datetime | None = None
    expires_at: datetime
    status: PatternStatus
    tolerance: Decimal
    level: Decimal
    evidence_ids: tuple[str, ...]
    measurements: dict[str, Decimal | int | str | None] = Field(default_factory=dict)


class ResearchHypothesis(ResearchRecord):
    id: str
    classification: str
    status: Literal["unconfirmed"] = "unconfirmed"
    explanations: tuple[str, ...]
    supporting_evidence_ids: tuple[str, ...]
    contradictory_evidence_ids: tuple[str, ...]
    probability: None = None


class FrameQuality(ResearchRecord):
    status: Literal["READY", "INSUFFICIENT_DATA", "GAPPED", "STALE", "CONFLICTED"]
    expected_candles: int
    available_candles: int
    missing_candles: int
    duplicate_candles: int
    last_closed_candle: datetime | None
    expected_last_closed_candle: datetime
    missing_timestamps: tuple[datetime, ...]
    conflict_ids: tuple[UUID, ...] = ()
    invalid_candle_ids: tuple[UUID, ...] = ()


class StructureObservation(ResearchRecord):
    label: str = "UNKNOWN"
    swings: tuple[SwingObservation, ...] = ()
    range_high: Decimal | None = None
    range_low: Decimal | None = None
    transition: str | None = None


class MomentumObservation(ResearchRecord):
    period: int | None = None
    parameters: dict[str, int] = Field(default_factory=dict)
    timestamp: datetime | None = None
    values: dict[str, Decimal | None] = Field(default_factory=dict)
    conditions: tuple[str, ...] = ("UNKNOWN",)


class VolumeObservation(ResearchRecord):
    window: int
    timestamp: datetime | None = None
    total_volume: Decimal | None = None
    rolling_average: Decimal | None = None
    relative_volume: Decimal | None = None
    z_score: Decimal | None = None
    condition: str = "UNKNOWN"
    taker_buy_volume: Decimal | None = None
    trade_side_proxy_available: bool = False


class DeviationObservation(ResearchRecord):
    timestamp: datetime | None = None
    price_z_scores: dict[str, Decimal | None] = Field(default_factory=dict)
    moving_average_deviation_pct: dict[str, Decimal | None] = Field(default_factory=dict)
    reference_mean: Decimal | None = None
    atr_normalized_deviation: Decimal | None = None
    deviation_condition: str = "UNKNOWN"
    bollinger_middle: Decimal | None = None
    bollinger_upper: Decimal | None = None
    bollinger_lower: Decimal | None = None
    bollinger_bandwidth: Decimal | None = None
    bollinger_percent_b: Decimal | None = None


class FrameResearch(ResearchRecord):
    timeframe: str
    quality: FrameQuality
    structure: StructureObservation = Field(default_factory=StructureObservation)
    trend: str = "UNKNOWN"
    volatility: str = "UNKNOWN"
    momentum_condition: str = "UNKNOWN"
    atr: Decimal | None = None
    reference_close: Decimal | None = None
    rsi: MomentumObservation = Field(default_factory=MomentumObservation)
    macd: MomentumObservation = Field(default_factory=MomentumObservation)
    ppo: MomentumObservation = Field(default_factory=MomentumObservation)
    volume: VolumeObservation
    deviations: DeviationObservation = Field(default_factory=DeviationObservation)
    patterns: tuple[PatternObservation, ...] = ()
    evidence: tuple[ResearchEvidence, ...] = ()
    hypotheses: tuple[ResearchHypothesis, ...] = ()
    warnings: tuple[str, ...] = ()


class ResearchSnapshot(ResearchRecord):
    native_indicator_evidence: NativeObservationEvidence | None = None
    workspace_id: UUID
    symbol_id: UUID
    symbol: str
    source_id: UUID
    observation_at: datetime
    higher_timeframe: str
    lower_timeframe: str
    higher: FrameResearch
    lower: FrameResearch
    supporting_evidence: tuple[ResearchEvidence, ...]
    contradictory_evidence: tuple[ResearchEvidence, ...]
    hypotheses: tuple[ResearchHypothesis, ...]
    warnings: tuple[str, ...]
    engine_version: str
    configuration_version: str
    configuration: ResearchConfiguration
    input_hash: str
    historical_only: Literal[True] = True


class ResearchSnapshotCreate(ApiSchema):
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    observation_at: datetime
    configuration: ResearchConfiguration = Field(default_factory=ResearchConfiguration)

    @field_validator("observation_at")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        return normalize_timestamp(value)


class ResearchSnapshotRead(ResearchRecord):
    id: UUID
    analysis_run_id: UUID | None
    snapshot: ResearchSnapshot
    created_at: datetime


class ResearchReplayCreate(ResearchSnapshotCreate):
    end_at: datetime
    step_candles: int = Field(default=1, ge=1, le=100)
    max_observations: int = Field(default=10, ge=1, le=25)

    @field_validator("end_at")
    @classmethod
    def utc_end(cls, value: datetime) -> datetime:
        return normalize_timestamp(value)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end_at < self.observation_at:
            raise ValueError("Replay end must follow observation timestamp")
        return self


class ResearchOutcomeCreate(ApiSchema):
    horizon_candles: int = Field(default=12, ge=1, le=500)
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        return normalize_timestamp(value)


class ResearchOutcomeRead(ResearchRecord):
    evaluation_version: str = "research_outcome_v1"
    id: UUID
    snapshot_id: UUID
    horizon_candles: int
    evaluated_at: datetime
    result: dict[str, object]
    created_at: datetime
