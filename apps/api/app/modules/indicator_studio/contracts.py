from datetime import UTC, datetime
from decimal import Decimal
from typing import Final, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from app.modules.candles.timeframes import Timeframe
from app.modules.indicators.native import (
    CALCULATION_VERSION as CALCULATION_VERSION,
    Scalar as Scalar,
)
from app.modules.market_research.schemas import FrameQuality, PatternObservation, SwingObservation

STUDIO_VERSION: Final[Literal["indicator_studio_v1"]] = "indicator_studio_v1"
Category = Literal[
    "trend",
    "momentum",
    "volatility",
    "volume",
    "statistics",
    "historical_structure",
    "research_intelligence",
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Appearance(Contract):
    color: str = Field(default="#70c8b9", pattern=r"^#[0-9a-fA-F]{6}$")
    secondary_color: str = Field(default="#d6af69", pattern=r"^#[0-9a-fA-F]{6}$")
    negative_color: str = Field(default="#e68079", pattern=r"^#[0-9a-fA-F]{6}$")
    line_width: int = Field(default=2, ge=1, le=4)
    line_style: Literal["solid", "dashed", "dotted"] = "solid"
    opacity: Decimal = Field(default=Decimal("1"), ge=0, le=1)
    shading: bool = True
    markers: bool = True
    labels: bool = True


class IndicatorInstance(Contract):
    id: UUID
    indicator_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]+$")
    calculation_version: Literal["native_indicators_v1"] = CALCULATION_VERSION
    parameters: dict[str, Scalar] = Field(default_factory=dict, max_length=32)
    appearance: Appearance = Field(default_factory=Appearance)
    visible: bool = True
    pane_id: str = Field(default="price", min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9_-]+$")


class PaneConfiguration(Contract):
    id: str = Field(min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=60)
    kind: Literal["price", "oscillator", "volume"]
    height: int = Field(default=150, ge=30, le=1000)
    collapsed: bool = False


class ChartAppearance(Contract):
    up_body: str = Field(default="#62c3b0", pattern=r"^#[0-9a-fA-F]{6}$")
    down_body: str = Field(default="#e68079", pattern=r"^#[0-9a-fA-F]{6}$")
    up_wick: str = Field(default="#62c3b0", pattern=r"^#[0-9a-fA-F]{6}$")
    down_wick: str = Field(default="#e68079", pattern=r"^#[0-9a-fA-F]{6}$")
    up_border: str = Field(default="#62c3b0", pattern=r"^#[0-9a-fA-F]{6}$")
    down_border: str = Field(default="#e68079", pattern=r"^#[0-9a-fA-F]{6}$")
    border_visible: bool = False
    price_scale: Literal["linear", "logarithmic", "percentage"] = "linear"
    auto_scale: bool = True
    grid_visible: bool = True


class HistoricalChartContext(Contract):
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    timeframe: Timeframe
    observation_at: datetime

    @field_validator("observation_at")
    @classmethod
    def utc_observation(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Historical context requires an explicit timezone")
        return value.astimezone(UTC)


class StudioConfiguration(Contract):
    version: Literal["indicator_studio_v1"] = STUDIO_VERSION
    indicators: tuple[IndicatorInstance, ...] = Field(default=(), max_length=24)
    panes: tuple[PaneConfiguration, ...] = Field(default=(), max_length=8)
    chart_type: Literal["candles", "bars", "line", "area"] = "candles"
    dashboard_mode: Literal["compact", "detailed"] = "compact"
    theme: Literal["dark", "light"] = "dark"
    chart: ChartAppearance = Field(default_factory=ChartAppearance)
    comparison_regime_instance_id: UUID | None = None
    comparison_timeframes: tuple[Timeframe, ...] = (
        Timeframe.FOUR_HOURS,
        Timeframe.ONE_HOUR,
        Timeframe.FIVE_MINUTES,
    )
    history_candles: int = Field(default=500, ge=20, le=2000)
    warmup_candles: int = Field(default=1000, ge=0, le=2000)
    historical_context: HistoricalChartContext | None = None
    toolbar_visible: bool = True
    drawings_visible: bool = True

    @model_validator(mode="after")
    def unique_instances(self) -> Self:
        if len({item.id for item in self.indicators}) != len(self.indicators):
            raise ValueError("Indicator instance identifiers must be unique")
        if len({pane.id for pane in self.panes}) != len(self.panes):
            raise ValueError("Pane identifiers must be unique")
        if not self.panes or self.panes[0].id != "price" or self.panes[0].kind != "price":
            raise ValueError("The first pane must be the price pane")
        if self.panes[0].collapsed:
            raise ValueError("Keep the main price pane expanded")
        if sum(pane.kind == "price" for pane in self.panes) != 1:
            raise ValueError("Only one price pane is supported")
        if any(item.pane_id not in {pane.id for pane in self.panes} for item in self.indicators):
            raise ValueError("Every indicator must reference an existing pane")
        if not 1 <= len(self.comparison_timeframes) <= 3 or len(
            set(self.comparison_timeframes)
        ) != len(self.comparison_timeframes):
            raise ValueError("Choose one to three distinct comparison timeframes")
        if self.comparison_regime_instance_id is not None and not any(
            item.id == self.comparison_regime_instance_id
            and item.indicator_id == "historical_market_regime"
            for item in self.indicators
        ):
            raise ValueError(
                "Comparison regime settings must reference a configured historical regime instance"
            )
        return self


class OutputDefinition(Contract):
    id: str
    name: str
    visualization: Literal["line", "histogram", "state"] = "line"
    unit: str = "price"


class IndicatorDefinition(Contract):
    id: str
    name: str
    description: str
    category: Category
    calculation_version: Literal["native_indicators_v1"] = CALCULATION_VERSION
    parameter_schema: dict[str, JsonValue]
    defaults: dict[str, Scalar]
    inputs: tuple[str, ...]
    outputs: tuple[OutputDefinition, ...]
    band_fill: tuple[str, str] | None = None
    compatible_panes: tuple[Literal["price", "oscillator", "volume"], ...]
    default_pane: str
    warmup_description: str
    quality_requirements: tuple[str, ...] = (
        "Same-source finalized candles",
        "Consecutive native timeframe",
        "Observation cutoff respected",
    )
    explanations: bool = True
    compatibility: str


class StudioLimits(Contract):
    history: int
    instances: int
    panes: int
    drawings: int


class StudioAvailability(Contract):
    enabled: bool
    version: str = STUDIO_VERSION
    can_persist: bool
    can_save_observation: bool
    limits: StudioLimits


class CalculationRequest(Contract):
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    timeframe: Timeframe
    observation_at: datetime
    configuration: StudioConfiguration
    candle_limit: int = Field(default=500, ge=20, le=2000)
    warmup_candles: int = Field(default=1000, ge=0, le=2000)
    discovery_observation_id: UUID | None = None
    research_snapshot_id: UUID | None = None
    simulation_id: UUID | None = None

    @field_validator("observation_at")
    @classmethod
    def utc_observation(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Observation must have a timezone")
        return value.astimezone(UTC)


class DatasetIdentity(Contract):
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    symbol: str
    exchange: str
    market: str
    timeframe: Timeframe
    observation_at: datetime
    start_at: datetime | None
    end_at: datetime | None
    fingerprint: str
    candle_count: int


class NumericalPoint(Contract):
    time: datetime
    available_at: datetime
    value: Decimal | None


class NumericalSeries(Contract):
    output_id: str
    values: tuple[Decimal | None, ...]


class Reading(Contract):
    output_id: str
    value: Decimal | None
    previous_value: Decimal | None = None


class IndicatorResult(Contract):
    instance_id: UUID
    indicator_id: str
    calculation_version: str = CALCULATION_VERSION
    calculation_identity: str
    parameters: dict[str, Scalar]
    status: Literal["ready", "warmup", "missing_data"]
    required_candles: int
    available_candles: int
    series: tuple[NumericalSeries, ...]
    readings: tuple[Reading, ...]
    explanation: str
    evidence_id: str
    warnings: tuple[str, ...] = ()


class HistoricalZone(Contract):
    id: str
    anchor: Decimal
    lower: Decimal
    upper: Decimal
    score: Decimal
    high_tests: int
    low_tests: int
    distinct_tests: int
    first_observation: datetime
    most_recent_observation: datetime
    available_at: datetime
    observation_cutoff: datetime
    pivot_ids: tuple[str, ...]
    explanation: str


class RegimeReading(Contract):
    calculation_version: str = CALCULATION_VERSION
    parameters: dict[str, JsonValue] = Field(default_factory=dict)
    timeframe: Timeframe
    observation_at: datetime
    available_at: datetime | None
    classification: Literal[
        "uptrend", "downtrend", "sideways", "transition", "insufficient_history"
    ]
    explanation: str
    values: tuple[Reading, ...]
    quality: FrameQuality


class HistoricalCandle(Contract):
    id: UUID
    timestamp: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None


class ObservationIntelligence(Contract):
    structure: str
    momentum: str
    agreement: str
    volume: str
    volatility: str
    deviation: str
    contradictions: tuple[str, ...]
    limitations: tuple[str, ...]


class IndicatorOverlay(Contract):
    instance_id: UUID
    zones: tuple[HistoricalZone, ...] = ()
    swings: tuple[SwingObservation, ...] = ()
    patterns: tuple[PatternObservation, ...] = ()


class CalculationResponse(Contract):
    version: str = STUDIO_VERSION
    dataset: DatasetIdentity
    comparison_datasets: tuple[DatasetIdentity, ...]
    quality: FrameQuality
    candles: tuple[HistoricalCandle, ...]
    indicators: tuple[IndicatorResult, ...]
    regimes: tuple[RegimeReading, ...]
    zones: tuple[HistoricalZone, ...]
    swings: tuple[SwingObservation, ...]
    patterns: tuple[PatternObservation, ...]
    overlay_instances: tuple[IndicatorOverlay, ...]
    intelligence: ObservationIntelligence
    research_snapshot_id: UUID | None
    calculation_identity: str
    numerical_cache_hits: int
    dependency_calculations: int
    warnings: tuple[str, ...]


class ProfileWrite(Contract):
    name: str = Field(min_length=1, max_length=100)
    configuration: StudioConfiguration
    expected_revision: int | None = Field(default=None, ge=1)


class ProfileRead(Contract):
    id: UUID
    name: str
    revision: int
    configuration: StudioConfiguration
    updated_at: datetime


class PreferenceWrite(Contract):
    configuration: StudioConfiguration
    expected_revision: int | None = Field(default=None, ge=1)


class PreferenceRead(Contract):
    configuration: StudioConfiguration
    revision: int | None


class TemplateRead(Contract):
    id: str
    name: str
    configuration: StudioConfiguration


class ProfileDuplicate(Contract):
    name: str = Field(min_length=1, max_length=100)


class DrawingPoint(Contract):
    time: datetime
    price: Decimal = Field(gt=0)

    @field_validator("time")
    @classmethod
    def utc_time(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("Drawing coordinates require a timezone")
        return value.astimezone(UTC)


class DrawingWrite(Contract):
    id: UUID
    symbol_id: UUID
    source_id: UUID
    timeframe: Timeframe
    observation_at: datetime
    tool: Literal["horizontal", "trendline", "rectangle", "zone", "ruler", "text"]
    points: tuple[DrawingPoint, ...] = Field(min_length=1, max_length=2)
    text: str = Field(default="", max_length=300)
    appearance: Appearance = Field(default_factory=Appearance)
    visible: bool = True
    locked: bool = False
    deleted: bool = False
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("observation_at")
    @classmethod
    def utc_observation(cls, value: datetime) -> datetime:
        return CalculationRequest.utc_observation(value)

    @model_validator(mode="after")
    def coordinates(self) -> Self:
        expected = 1 if self.tool in {"horizontal", "text"} else 2
        if len(self.points) != expected:
            raise ValueError("Wrong number of drawing coordinates")
        if any(point.time > self.observation_at for point in self.points):
            raise ValueError("Drawing points cannot exceed their historical observation")
        return self


class DrawingRead(DrawingWrite):
    revision: int
    created_at: datetime
    updated_at: datetime
    exchange: str
    market: str
