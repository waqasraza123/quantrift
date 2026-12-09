from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from app.modules.candles.timeframes import Timeframe
from app.modules.indicators.native import Scalar


class NativeDatasetEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    workspace_id: UUID
    symbol_id: UUID
    source_id: UUID
    timeframe: Timeframe
    symbol: str
    exchange: str
    market: str
    expected_candles: int = Field(ge=1, le=4000)
    observation_at: datetime
    start_at: datetime | None
    end_at: datetime | None
    fingerprint: str
    candle_count: int = Field(ge=0, le=4000)


class NativeReading(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    output_id: str
    value: Decimal | None
    previous_value: Decimal | None = None


class NativeIndicatorEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    instance_id: UUID
    indicator_id: str
    calculation_version: str
    parameters: dict[str, Scalar]
    status: str
    readings: tuple[NativeReading, ...]
    explanation: str
    definition: dict[str, JsonValue]


class NativeObservationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["native_observation_v1"] = "native_observation_v1"
    observation_at: datetime
    dataset_identity: str
    calculation_identity: str
    selection_identity: str = ""
    configuration: dict[str, JsonValue]
    datasets: tuple[NativeDatasetEvidence, ...] = Field(max_length=4)
    indicators: tuple[NativeIndicatorEvidence, ...] = Field(max_length=24)
    regimes: tuple[dict[str, JsonValue], ...] = Field(max_length=3)
    zones: tuple[dict[str, JsonValue], ...] = Field(max_length=4)
    swings: tuple[dict[str, JsonValue], ...] = Field(default=(), max_length=150)
    patterns: tuple[dict[str, JsonValue], ...] = Field(default=(), max_length=150)
    limitations: tuple[str, ...]
