from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Source = Literal["close", "open", "high", "low", "hl2", "hlc3", "ohlc4"]
Smoothing = Literal["sma", "rma"]


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class NoParameters(Parameters):
    pass


class SimpleAverageParameters(Parameters):
    period: int = Field(default=20, ge=2, le=500, description="Number of completed observations")
    source: Source = "close"


class AverageParameters(SimpleAverageParameters):
    initialization: Literal["first_value", "sma_seed"] = "first_value"


class BandsParameters(Parameters):
    period: int = Field(default=20, ge=2, le=500)
    multiplier: Decimal = Field(default=Decimal(2), gt=0, le=10)
    source: Source = "close"


class ATRParameters(Parameters):
    period: int = Field(default=14, ge=2, le=500)
    smoothing: Smoothing = "rma"


class RSIParameters(Parameters):
    period: int = Field(default=14, ge=2, le=500)
    source: Source = "close"


class MomentumParameters(Parameters):
    fast: int = Field(default=12, ge=2, le=250)
    slow: int = Field(default=26, ge=3, le=500)
    signal: int = Field(default=9, ge=2, le=250)
    source: Source = "close"
    initialization: Literal["first_value", "sma_seed"] = "first_value"

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.fast >= self.slow:
            raise ValueError("Fast period must be less than slow period")
        return self


class DMIParameters(Parameters):
    di_period: int = Field(default=14, ge=2, le=250)
    adx_period: int = Field(default=14, ge=2, le=250)


class TrendMagicParameters(Parameters):
    cci_period: int = Field(default=20, ge=2, le=250)
    atr_period: int = Field(default=5, ge=2, le=250)
    multiplier: Decimal = Field(default=Decimal("1.5"), gt=0, le=10)
    smoothing: Smoothing = "sma"


class SqueezeParameters(Parameters):
    period: int = Field(default=20, ge=2, le=250)
    bb_multiplier: Decimal = Field(default=Decimal(2), gt=0, le=10)
    inner_multiplier: Decimal = Field(default=Decimal(1), gt=0, le=10)
    middle_multiplier: Decimal = Field(default=Decimal("1.5"), gt=0, le=10)
    outer_multiplier: Decimal = Field(default=Decimal(2), gt=0, le=10)
    smoothing: Smoothing = "sma"

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if not self.inner_multiplier < self.middle_multiplier < self.outer_multiplier:
            raise ValueError("Keltner multipliers must increase from inner to outer")
        return self


class WindowParameters(Parameters):
    period: int = Field(default=20, ge=2, le=500)


class StatisticsParameters(WindowParameters):
    source: Source = "close"
    ema_period: int = Field(default=20, ge=2, le=500)
    atr_period: int = Field(default=14, ge=2, le=250)


class PercentileParameters(Parameters):
    period: int = Field(default=14, ge=2, le=250)
    lookback: int = Field(default=100, ge=10, le=500)
    metric: Literal["atr", "bandwidth"] = "atr"
    tie_method: Literal["midrank", "weak"] = "midrank"


class StructureParameters(Parameters):
    left: int = Field(default=5, ge=1, le=20)
    confirmation: int = Field(default=5, ge=1, le=20)
    lookback: int = Field(default=300, ge=30, le=1000)
    atr_tolerance: Decimal = Field(default=Decimal("0.25"), ge=0, le=3)


class ZoneParameters(StructureParameters):
    max_zones: int = Field(default=4, ge=1, le=4)
    min_tests: int = Field(default=2, ge=2, le=20)
    min_separation: int = Field(default=5, ge=1, le=100)
    half_width_atr: Decimal = Field(default=Decimal("0.35"), gt=0, le=3)
    half_life: int = Field(default=75, ge=5, le=1000)
    touch_weight: Decimal = Field(default=Decimal(2), ge=0, le=10)
    recency_weight: Decimal = Field(default=Decimal(2), ge=0, le=10)
    algorithm: Literal["newest_fixed_anchor_v1"] = "newest_fixed_anchor_v1"


class RegimeParameters(Parameters):
    fast: int = Field(default=20, ge=2, le=100)
    middle: int = Field(default=50, ge=3, le=250)
    slow: int = Field(default=100, ge=4, le=500)
    slope_bars: int = Field(default=3, ge=1, le=30)
    adx_threshold: Decimal = Field(default=Decimal(20), ge=5, le=60)
    di_period: int = Field(default=14, ge=2, le=100)
    adx_period: int = Field(default=14, ge=2, le=100)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if not self.fast < self.middle < self.slow:
            raise ValueError("Regime average periods must be ordered")
        return self
