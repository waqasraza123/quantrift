from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Horizon(StrEnum):
    INTRADAY = "intraday"
    SWING = "swing"
    BOTH = "both"


class RankingPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["futures-trend-v1"] = "futures-trend-v1"
    candle_count: int = Field(default=160, ge=100, le=498)
    fast_period: int = Field(default=21, ge=5, le=40)
    slow_period: int = Field(default=50, ge=41, le=80)
    slope_bars: int = Field(default=3, ge=1, le=10)
    momentum_period: int = Field(default=14, ge=5, le=30)
    volume_period: int = Field(default=20, ge=5, le=40)
    breakout_period: int = Field(default=20, ge=5, le=40)
    min_rsi_long: Decimal = Field(default=Decimal("52"), ge=50, le=65)
    max_rsi_long: Decimal = Field(default=Decimal("75"), ge=65, le=90)
    min_atr_percent: Decimal = Field(default=Decimal("0.05"), gt=0, le=1)
    max_atr_percent: Decimal = Field(default=Decimal("5"), gt=1, le=20)
    max_extension_atr: Decimal = Field(default=Decimal("3"), gt=0, le=10)
    trend_weight: Decimal = Field(default=Decimal("30"), ge=0, le=100)
    slope_weight: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    momentum_weight: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    volume_weight: Decimal = Field(default=Decimal("20"), ge=0, le=100)
    breakout_weight: Decimal = Field(default=Decimal("10"), ge=0, le=100)
    trend_full_scale_atr: Decimal = Field(default=Decimal("2"), ge=Decimal("0.01"), le=100)
    slope_full_scale_atr: Decimal = Field(default=Decimal("0.5"), ge=Decimal("0.01"), le=100)
    volume_full_scale: Decimal = Field(default=Decimal("2"), ge=Decimal("0.1"), le=100)
    funding_penalty_points: Decimal = Field(default=Decimal("10"), ge=0, le=30)
    spread_penalty_points: Decimal = Field(default=Decimal("10"), ge=0, le=30)

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        weights = (
            self.trend_weight,
            self.slope_weight,
            self.momentum_weight,
            self.volume_weight,
            self.breakout_weight,
        )
        if sum(weights) != 100:
            raise ValueError("Ranking weights must total 100")
        if self.min_rsi_long >= self.max_rsi_long:
            raise ValueError("Momentum bounds must be ordered")
        return self


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str | None = Field(default=None, min_length=1, max_length=600)
    horizon: Horizon = Horizon.BOTH
    limit_per_side: int = Field(default=10, ge=1, le=25)
    universe_limit: int = Field(default=100, ge=20, le=100)
    min_quote_volume_usdt: Decimal = Field(default=Decimal("10000000"), ge=0, le=10**15)
    max_spread_bps: Decimal = Field(default=Decimal("10"), ge=Decimal("0.01"), le=100)
    max_abs_funding_rate: Decimal = Field(
        default=Decimal("0.001"), ge=Decimal("0.000001"), le=Decimal("0.01")
    )
    min_listing_days: int = Field(default=7, ge=0, le=365)
    min_score: Decimal = Field(default=Decimal("40"), ge=0, le=100)


class FuturesBar(BaseModel):
    model_config = ConfigDict(frozen=True)

    open_time_ms: int
    close_time_ms: int
    open: Decimal = Field(gt=0)
    high: Decimal = Field(gt=0)
    low: Decimal = Field(gt=0)
    close: Decimal = Field(gt=0)
    volume: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def validate_prices(self) -> Self:
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("Invalid OHLC bounds")
        if self.high < self.low or self.close_time_ms <= self.open_time_ms:
            raise ValueError("Invalid candle range")
        return self


class FuturesMarket(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    base_asset: str
    quote_volume_usdt: Decimal
    change_24h_percent: Decimal
    mark_price: Decimal
    funding_rate: Decimal
    next_funding_at: datetime
    spread_bps: Decimal
    market_data_at: datetime


class Candidate(BaseModel):
    symbol: str
    base_asset: str
    direction: Literal["long", "short"]
    score: Decimal
    last_closed_price: Decimal
    mark_price: Decimal
    quote_volume_usdt: Decimal
    change_24h_percent: Decimal
    funding_rate: Decimal
    next_funding_at: datetime
    spread_bps: Decimal
    market_data_at: datetime
    context_closed_at: datetime
    setup_closed_at: datetime
    metrics: dict[str, Decimal]
    score_components: dict[str, Decimal]
    reasons: list[str]
    warnings: list[str]


class Exclusion(BaseModel):
    symbol: str
    reason: str


class SeriesReference(BaseModel):
    symbol: str
    symbol_id: UUID
    timeframe: str
    start_time: datetime
    end_time: datetime
    candle_count: int
    fingerprint: str


class HorizonResult(BaseModel):
    horizon: Horizon
    context_timeframe: str
    setup_timeframe: str
    evaluated_count: int
    qualified_long_count: int
    qualified_short_count: int
    longs: list[Candidate]
    shorts: list[Candidate]
    exclusions: list[Exclusion]


class ScanResult(BaseModel):
    market: Literal["binance_usdt_perpetual_futures"] = "binance_usdt_perpetual_futures"
    scan_id: str
    source_id: UUID | None = None
    input_series: list[SeriesReference] = Field(default_factory=list)
    started_at: datetime
    completed_at: datetime
    candle_cutoff_at: datetime
    expires_at: datetime
    request: ScanRequest
    policy: RankingPolicy
    eligible_contract_count: int
    liquid_contract_count: int
    selected_symbols: list[str]
    universe_exclusions: list[Exclusion]
    results: list[HorizonResult]
    warnings: list[str]
