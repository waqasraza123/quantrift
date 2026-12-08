from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.core.schemas import ApiSchema
from app.modules.backtest_experiments.research.session_rules import research_timezone
from app.modules.candles.timeframes import (
    normalize_timestamp,
    timeframe_duration,
    timestamp_aligns_with_timeframe,
)
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.outcomes.research_statistics import ResearchOutcomeDefinition

RESEARCH_EXPERIMENT_VERSION = "research_experiment_v1"
STATISTICS_VERSION = "research_statistics_v1"
FEATURES_VERSION = "research_features_v1"
RESEARCH_QUEUE = "historical_research"
Dimension = Literal[
    "symbol",
    "exchange",
    "market_type",
    "timeframes",
    "pattern_type",
    "momentum_disagreement",
    "rsi_condition",
    "macd_condition",
    "ppo_condition",
    "trend",
    "volatility",
    "higher_trend",
    "higher_volatility",
    "higher_rsi_condition",
    "higher_macd_condition",
    "higher_ppo_condition",
    "volume_condition",
    "price_deviation",
    "day_of_week",
    "utc_session",
    "configuration_version",
]


PatternKind = Literal[
    "regular_bullish_divergence",
    "regular_bearish_divergence",
    "hidden_bullish_divergence",
    "hidden_bearish_divergence",
    "equal_low_momentum_disagreement",
    "equal_high_momentum_disagreement",
    "double_bottom",
    "double_top",
    "structural_break_high",
    "structural_break_low",
    "failed_break_high",
    "failed_break_low",
]


class ResearchValue(ApiSchema):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ResearchSeriesSelection(ResearchValue):
    symbol_id: UUID
    source_id: UUID


class ResearchSession(ResearchValue):
    name: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9_.-]+$")
    timezone: str = Field(
        default="UTC", min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_+./-]+$"
    )
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=0, le=1440)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.start_minute == self.end_minute:
            raise ValueError("Session boundaries must differ")
        try:
            research_timezone(self.timezone)
        except (ZoneInfoNotFoundError, OSError) as error:
            raise ValueError("Unknown session timezone") from error
        return self


class CohortFilter(ResearchValue):
    dimension: Dimension
    values: tuple[str, ...] = Field(min_length=1, max_length=20)

    @field_validator("values")
    @classmethod
    def bounded_values(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value.strip() or len(value) > 100 for value in values):
            raise ValueError("Cohort filter values must be nonempty and bounded")
        return values


class SampleRequirements(ResearchValue):
    version: Literal["sample_requirements_v1"] = "sample_requirements_v1"
    minimum: int = Field(default=20, ge=2, le=10000)
    moderate: int = Field(default=100, ge=3, le=10000)
    large: int = Field(default=500, ge=4, le=10000)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if not self.minimum < self.moderate < self.large:
            raise ValueError("Sample thresholds must increase")
        return self


class ResearchExperimentCreate(ResearchValue):
    workspace_id: UUID
    name: str = Field(min_length=1, max_length=160)
    revision: str = Field(default="1", min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    series: tuple[ResearchSeriesSelection, ...] = Field(min_length=1, max_length=30)
    start_at: datetime
    end_at: datetime
    data_cutoff_at: datetime
    cadence_candles: int = Field(default=1, ge=1, le=288)
    research_configuration: ResearchConfiguration = Field(default_factory=ResearchConfiguration)
    outcome_definition: ResearchOutcomeDefinition = Field(default_factory=ResearchOutcomeDefinition)
    horizons_minutes: tuple[int, ...] = (15, 30, 60, 120, 240, 1440)
    pattern_types: tuple[PatternKind, ...] = Field(default=(), max_length=16)
    cohort_dimensions: tuple[Dimension, ...] = ("pattern_type", "trend", "volatility")
    cohort_filters: tuple[CohortFilter, ...] = Field(default=(), max_length=8)
    sampling_policy: Literal["non_overlapping", "deduplicated"] = "non_overlapping"
    confidence_level: Decimal = Field(
        default=Decimal("0.95"), ge=Decimal("0.8"), le=Decimal("0.999")
    )
    sample_requirements: SampleRequirements = Field(default_factory=SampleRequirements)
    deviation_period: int = Field(default=20, ge=2, le=200)
    deviation_boundaries: tuple[Decimal, ...] = (Decimal(-2), Decimal(-1), Decimal(1), Decimal(2))
    partition_boundaries: tuple[datetime, datetime]
    stability_difference: Decimal = Field(default=Decimal("0.15"), gt=0, le=1)
    sessions_version: Literal["research_sessions_v1"] = "research_sessions_v1"
    sessions: tuple[ResearchSession, ...] = (
        ResearchSession(name="utc_00_08", start_minute=0, end_minute=480),
        ResearchSession(name="utc_08_16", start_minute=480, end_minute=960),
        ResearchSession(name="utc_16_24", start_minute=960, end_minute=1440),
    )

    @field_validator("name")
    @classmethod
    def meaningful_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Experiment name cannot be blank")
        return value.strip()

    @field_validator("start_at", "end_at", "data_cutoff_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("An explicit UTC offset is required")
        return normalize_timestamp(value)

    @field_validator("partition_boundaries")
    @classmethod
    def utc_partitions(cls, values: tuple[datetime, datetime]) -> tuple[datetime, datetime]:
        if any(value.tzinfo is None for value in values):
            raise ValueError("Partition boundaries require UTC offsets")
        return normalize_timestamp(values[0]), normalize_timestamp(values[1])

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            not self.start_at
            < self.partition_boundaries[0]
            < self.partition_boundaries[1]
            < self.end_at
        ):
            raise ValueError(
                "Development, validation, and reserved partitions must be chronological"
            )
        if self.end_at > self.data_cutoff_at:
            raise ValueError("Dataset end cannot follow its frozen data cutoff")
        lower = self.research_configuration.lower_timeframe
        if any(
            not timestamp_aligns_with_timeframe(value, lower)
            for value in (self.start_at, self.end_at, *self.partition_boundaries)
        ):
            raise ValueError("Dataset and partition boundaries must align with lower timeframe")
        if len(set((item.symbol_id, item.source_id) for item in self.series)) != len(self.series):
            raise ValueError("Series selections must be distinct")
        if len({item.symbol_id for item in self.series}) != len(self.series):
            raise ValueError("Select one explicit source per symbol")
        if not 1 <= len(self.horizons_minutes) <= 8 or len(set(self.horizons_minutes)) != len(
            self.horizons_minutes
        ):
            raise ValueError("Choose 1–8 distinct horizons")
        seconds = int(timeframe_duration(lower).total_seconds())
        if any(
            horizon <= 0 or horizon * 60 % seconds or not 1 <= horizon * 60 // seconds <= 500
            for horizon in self.horizons_minutes
        ):
            raise ValueError("Horizons must contain 1–500 complete lower-timeframe candles")
        if not 1 <= len(self.cohort_dimensions) <= 4 or len(set(self.cohort_dimensions)) != len(
            self.cohort_dimensions
        ):
            raise ValueError("Choose 1–4 distinct cohort dimensions")
        if not 1 <= len(self.sessions) <= 8 or len({item.name for item in self.sessions}) != len(
            self.sessions
        ):
            raise ValueError("Choose 1–8 uniquely named sessions")
        if self.deviation_period not in self.research_configuration.deviation_windows:
            raise ValueError("Deviation period must be present in the snapshot configuration")
        if not 1 <= len(self.deviation_boundaries) <= 8 or any(
            not value.is_finite() for value in self.deviation_boundaries
        ):
            raise ValueError("Choose 1–8 finite deviation boundaries")
        if tuple(sorted(set(self.deviation_boundaries))) != self.deviation_boundaries:
            raise ValueError("Deviation boundaries must increase strictly")
        if any(not value.strip() or len(value) > 80 for value in self.pattern_types):
            raise ValueError("Pattern names must be bounded nonempty identifiers")
        return self

    @property
    def observations_per_series(self) -> int:
        candles = (self.end_at - self.start_at) // timeframe_duration(
            self.research_configuration.lower_timeframe
        )
        return (candles + self.cadence_candles - 1) // self.cadence_candles

    @property
    def total_observations(self) -> int:
        return self.observations_per_series * len(self.series)


class ResearchExperimentRead(ApiSchema):
    id: UUID
    workspace_id: UUID
    name: str
    status: str
    experiment_version: str
    dataset_identity: str
    manifest: dict[str, object]
    progress: dict[str, object]
    results: dict[str, object] | None
    error_message: str | None
    created_at: datetime


class ResearchCaseSearch(ResearchValue):
    snapshot_id: UUID
    limit: int = Field(default=10, ge=1, le=30)


class ResearchRetryRequest(ResearchValue):
    reason: str = Field(min_length=1, max_length=300)
