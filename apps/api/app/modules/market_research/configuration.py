from datetime import timedelta
from decimal import Decimal
from typing import Literal, Self

from pydantic import ConfigDict, Field, model_validator

from app.core.schemas import ApiSchema
from app.modules.candles.timeframes import Timeframe, timeframe_duration

ENGINE_VERSION = "market_research_v1"


class ResearchConfiguration(ApiSchema):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: Literal["research_config_v1"] = "research_config_v1"
    revision: str = Field(default="1", min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    higher_timeframe: Timeframe = Timeframe.ONE_HOUR
    lower_timeframe: Timeframe = Timeframe.FIVE_MINUTES
    candle_window: int = Field(default=250, ge=20, le=1000)
    swing_left: int = Field(default=3, ge=1, le=20)
    swing_right: int = Field(default=3, ge=1, le=20)
    price_atr_tolerance: Decimal = Field(default=Decimal("0.25"), ge=0, le=3)
    price_fraction_tolerance: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.05"))
    min_swing_separation: int = Field(default=4, ge=1, le=100)
    max_swing_separation: int = Field(default=80, ge=2, le=500)
    pattern_expiry_bars: int = Field(default=40, ge=1, le=500)
    require_confirmed_swings: bool = True
    max_observations: int = Field(default=150, ge=10, le=500)
    regime_ma_atr_tolerance: Decimal = Field(default=Decimal("0.1"), ge=0, le=3)
    rsi_period: int = Field(default=14, ge=2, le=100)
    rsi_extreme_low: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    rsi_low: Decimal = Field(default=Decimal("30"), ge=0, le=100)
    rsi_midpoint: Decimal = Field(default=Decimal("50"), ge=0, le=100)
    rsi_high: Decimal = Field(default=Decimal("70"), ge=0, le=100)
    rsi_extreme_high: Decimal = Field(default=Decimal("80"), ge=0, le=100)
    rsi_tolerance: Decimal = Field(default=Decimal("2"), ge=0, le=100)
    macd_fast: int = Field(default=12, ge=2, le=100)
    macd_slow: int = Field(default=26, ge=3, le=200)
    macd_signal: int = Field(default=9, ge=2, le=100)
    macd_atr_tolerance: Decimal = Field(default=Decimal("0.02"), ge=0, le=2)
    ppo_tolerance: Decimal = Field(default=Decimal("0.05"), ge=0, le=10)
    atr_period: int = Field(default=14, ge=2, le=100)
    volume_window: int = Field(default=20, ge=2, le=200)
    volume_expansion: Decimal = Field(default=Decimal("1.5"), gt=1, le=10)
    volume_contraction: Decimal = Field(default=Decimal("0.7"), ge=0, lt=1)
    volume_climax_z: Decimal = Field(default=Decimal("3"), gt=0, le=10)
    deviation_windows: tuple[int, ...] = (20, 50, 100)
    moving_average_periods: tuple[int, ...] = (9, 21, 50)
    reference_mean_period: int = Field(default=50, ge=2, le=200)
    bollinger_period: int = Field(default=20, ge=2, le=200)
    bollinger_multiplier: Decimal = Field(default=Decimal("2"), gt=0, le=5)
    volatility_expansion: Decimal = Field(default=Decimal("1.25"), gt=1, le=5)
    volatility_compression: Decimal = Field(default=Decimal("0.75"), gt=0, lt=1)
    rejection_wick_fraction: Decimal = Field(default=Decimal("0.5"), gt=0, le=1)
    double_pattern_recovery_atr: Decimal = Field(default=Decimal("1"), gt=0, le=10)
    breakout_acceptance_bars: int = Field(default=2, ge=1, le=20)
    breakout_failure_bars: int = Field(default=6, ge=1, le=50)

    @model_validator(mode="after")
    def validate_relationships(self) -> Self:
        higher = timeframe_duration(self.higher_timeframe)
        lower = timeframe_duration(self.lower_timeframe)
        if higher <= lower or higher % lower != timedelta(0):
            raise ValueError("Higher timeframe must be a larger whole multiple of lower timeframe")
        if self.macd_fast >= self.macd_slow:
            raise ValueError("MACD fast period must be smaller than slow period")
        if not (
            self.rsi_extreme_low
            < self.rsi_low
            < self.rsi_midpoint
            < self.rsi_high
            < self.rsi_extreme_high
        ):
            raise ValueError("RSI thresholds must increase strictly")
        if self.min_swing_separation >= self.max_swing_separation:
            raise ValueError("Swing separation limits must increase")
        for periods in (self.deviation_windows, self.moving_average_periods):
            if not periods or len(periods) > 8 or len(set(periods)) != len(periods):
                raise ValueError("Select 1–8 distinct periods")
            if any(period < 2 or period > 200 for period in periods):
                raise ValueError("Research periods must be between 2 and 200")
        minimum = max(
            self.macd_slow + self.macd_signal - 1,
            self.rsi_period + 1,
            self.atr_period * 2,
            self.reference_mean_period,
            self.volume_window + 1,
            self.bollinger_period,
            *self.deviation_windows,
            *self.moving_average_periods,
            self.swing_left + self.swing_right + 1,
        )
        if self.candle_window < minimum:
            raise ValueError(
                f"Candle window requires at least {minimum} candles for this configuration"
            )
        return self
