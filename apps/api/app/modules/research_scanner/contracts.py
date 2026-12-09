from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import (
    DatasetIdentity,
    HistoricalZone,
    Reading,
    RegimeReading,
    StudioConfiguration,
)
from app.modules.indicators.native import CALCULATION_VERSION, Scalar
from app.modules.market_research.schemas import FrameQuality, SwingObservation

DISCOVERY_VERSION = "historical_discovery_v1"
RESEARCH_QUEUE = "research_discovery"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class EventCategory(StrEnum):
    REGIME_TRANSITION = "regime_transition"
    COMPRESSION = "volatility_compression"
    EXPANSION = "volatility_expansion"
    VOLUME = "unusual_volume"
    PRICE_EXTREME = "statistical_price_extreme"
    MOMENTUM = "momentum_disagreement"
    STRUCTURE = "confirmed_structure_change"
    TIMEFRAMES = "timeframe_disagreement"
    STRENGTH = "directional_strength_change"
    RANGE = "unusual_candle_range"


class DatasetSelection(Contract):
    source_id: UUID
    symbol_id: UUID


class DatasetRead(DatasetSelection):
    symbol: str
    exchange: str
    market: str


class DiscoveryConfiguration(Contract):
    calculation_version: Literal["native_indicators_v1"] = CALCULATION_VERSION
    version: str = Field(default=DISCOVERY_VERSION, pattern="^historical_discovery_v1$")
    universe: str = Field(default="available", pattern="^(available|watchlist|collection)$")
    watchlist_id: UUID | None = None
    datasets: tuple[DatasetSelection, ...] = Field(default=(), max_length=200)
    max_datasets: int = Field(default=40, ge=1, le=200)
    timeframes: tuple[Timeframe, ...] = (
        Timeframe.FOUR_HOURS,
        Timeframe.ONE_HOUR,
        Timeframe.FIVE_MINUTES,
    )
    history_candles: int = Field(default=300, ge=150, le=1000)
    relative_volume_threshold: float = Field(default=1.8, ge=1, le=20)
    zscore_threshold: float = Field(default=2, ge=1, le=10)
    adx_change_threshold: float = Field(default=3, ge=1, le=30)
    bandwidth_growth_threshold: float = Field(default=1.25, ge=1.01, le=5)
    range_atr_threshold: float = Field(default=2, ge=1, le=10)

    @model_validator(mode="after")
    def validate_universe(self) -> "DiscoveryConfiguration":
        if self.universe == "watchlist" and self.watchlist_id is None:
            raise ValueError("Select a research watchlist")
        if self.universe == "collection" and not self.datasets:
            raise ValueError("Select at least one historical dataset")
        if not 1 <= len(self.timeframes) <= 3 or len(set(self.timeframes)) != len(self.timeframes):
            raise ValueError("Choose one to three distinct native timeframes")
        if set(self.timeframes) - {
            Timeframe.FOUR_HOURS,
            Timeframe.ONE_HOUR,
            Timeframe.FIVE_MINUTES,
        }:
            raise ValueError("Research discovery supports native 4h, 1h and 5m datasets")
        return self


class DeliveryPreferences(Contract):
    enabled: bool = False
    muted: bool = False
    quiet_enabled: bool = False
    quiet_start: str = Field(default="22:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    email_channel_id: UUID | None = None
    email_opt_in: bool = False
    daily_digest: bool = True

    @model_validator(mode="after")
    def validate_channel(self) -> "DeliveryPreferences":
        if self.email_opt_in and self.email_channel_id is None:
            raise ValueError("Email requires an explicitly selected authorized channel")
        if self.quiet_enabled and self.quiet_start == self.quiet_end:
            raise ValueError("Quiet hours must leave a delivery window")
        return self


class DeliveryAttempt(Contract):
    at: datetime
    attempt: int = Field(ge=1, le=5)
    delivered: bool | None = None
    provider: str = Field(pattern="^(in_app|email)$")
    provider_status: int | None = Field(default=None, ge=100, le=599)


class DeliveryReceipt(Contract):
    version: Literal["research_delivery_v1"] = "research_delivery_v1"
    first_attempt_at: datetime | None = None
    target_identity: str | None = Field(default=None, min_length=64, max_length=64)
    provider: str | None = None
    history: tuple[DeliveryAttempt, ...] = Field(default=(), max_length=5)


class ScheduleWrite(Contract):
    enabled: bool = False
    delivery_time: str = Field(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="Asia/Karachi", max_length=80)
    configuration: DiscoveryConfiguration = Field(default_factory=DiscoveryConfiguration)
    notifications: DeliveryPreferences = Field(default_factory=DeliveryPreferences)
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, ValueError) as error:
            raise ValueError("Select a valid IANA timezone") from error
        return value


class ScheduleRead(Contract):
    id: UUID | None
    revision: int | None
    settings: ScheduleWrite
    next_run_at: datetime | None
    email_available: bool = False
    last_error_code: str | None = None
    configuration_available: bool = True


class RunRequest(Contract):
    idempotency_key: UUID
    observation_at: datetime | None = None

    @field_validator("observation_at")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Historical cutoff requires a timezone")
        return value


class RunRead(Contract):
    id: UUID
    status: str
    observation_at: datetime
    scheduled_for: datetime
    timezone: str
    configuration_json: DiscoveryConfiguration
    coverage_json: "CoverageReport"
    digest_json: "DigestDescription"
    cursor: int
    dataset_count: int
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    @field_validator("coverage_json", mode="before")
    @classmethod
    def summary_coverage(cls, value: object) -> object:
        return (
            {key: item for key, item in value.items() if key != "frames"}
            if isinstance(value, dict)
            else value
        )


class ObservationRead(Contract):
    id: UUID
    run_id: UUID
    symbol_id: UUID
    source_id: UUID
    symbol: str
    timeframe: Timeframe
    observation_at: datetime
    category: EventCategory
    explanation: str
    evidence_json: "DiscoveryEvidence"
    quality: str
    snapshot_id: UUID | None
    notes: str
    saved: bool


class ObservationUpdate(Contract):
    saved: bool
    notes: str = Field(default="", max_length=5000)


class ObservationDetail(Contract):
    observation: ObservationRead
    configuration: StudioConfiguration
    chart_url: str


class InboxMessage(Contract):
    id: UUID
    channel: str
    event_type: str
    title: str
    body: str
    payload_json: dict[str, JsonValue]
    status: str
    read_at: datetime | None
    created_at: datetime
    attempts: int
    error_message: str | None
    result_json: dict[str, JsonValue] | None


class InboxRead(Contract):
    unread_count: int
    messages: list[InboxMessage]


class Availability(Contract):
    enabled: bool
    notifications_enabled: bool
    email_available: bool = False
    earliest_excluded_at: datetime
    max_datasets: int
    can_write: bool
    history_limit: int


class CoverageProblem(Contract):
    symbol: str
    source_id: UUID
    timeframe: str | None = None
    reason: str | None = None
    quality: str | None = None
    unavailable_indicators: list[str] = Field(default_factory=list)


class CoverageReport(Contract):
    universe_problem: str | None = None
    truncated: bool = False
    examined: int = 0
    markets_examined: int = 0
    skipped: list[CoverageProblem] = Field(default_factory=list)
    problems: list[CoverageProblem] = Field(default_factory=list)
    cache_hits: int = 0
    calculations: int = 0
    observations: int = 0
    observation_limit_reached: bool = False


class DigestObservation(Contract):
    id: UUID
    symbol: str
    timeframe: str
    observation_at: datetime
    explanation: str
    supporting_evidence: list[str]
    contradictory_evidence: list[str]
    url: str


class DigestDescription(Contract):
    observation_at: datetime | None = None
    dataset_count: int = 0
    examined: int = 0
    observation_count: int | None = None
    markets_examined: int = 0
    distribution: dict[str, int] = Field(default_factory=dict)
    categories: dict[str, list[DigestObservation]] = Field(default_factory=dict)
    coverage: CoverageReport | None = None
    limitations: list[str] = Field(default_factory=list)
    duration_seconds: float = 0


class SelectedIndicator(Contract):
    instance_id: UUID
    indicator_id: str
    calculation_version: str
    calculation_identity: str
    parameters: dict[str, Scalar]
    status: str
    required_candles: int
    available_candles: int
    readings: tuple[Reading, ...]
    explanation: str
    evidence_id: str
    warnings: tuple[str, ...]


class FrameIndicator(Contract):
    indicator_id: str
    instance_id: UUID
    calculation_version: str
    parameters: dict[str, Scalar]
    status: str
    readings: tuple[Reading, ...]


class FrameCoverage(Contract):
    dataset: DatasetIdentity
    quality: FrameQuality
    indicators: tuple[FrameIndicator, ...]


class DiscoveryEvidence(Contract):
    native_observation_at: datetime
    discovery_version: str
    calculation_version: str
    calculation_identity: str
    configuration: DiscoveryConfiguration
    dataset: DatasetIdentity
    comparison_datasets: list[DatasetIdentity]
    quality: FrameQuality
    readings: list[SelectedIndicator]
    regimes: list[RegimeReading]
    zones: list[HistoricalZone]
    swings: list[SwingObservation]
    supporting_evidence: list[str]
    contradictory_evidence: list[str]
    limitations: list[str]
