from datetime import datetime
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.core.schemas import ApiReadSchema, ApiSchema


class MonitoringSettings(ApiSchema):
    enabled: bool = False
    mode: Literal['manual', 'automatic'] = 'manual'
    symbols: list[str] = Field(default_factory=list, max_length=200)
    timeframes: list[Literal['5m', '1h']] = Field(default_factory=lambda: ['5m', '1h'], min_length=1, max_length=2)
    history_candles: int = Field(default=250, ge=250, le=1000)
    max_symbols: int = Field(default=30, ge=1, le=200)
    min_quote_volume: Decimal = Field(default=Decimal('10000000'), ge=0)
    include_symbols: list[str] = Field(default_factory=list, max_length=200)
    exclude_symbols: list[str] = Field(default_factory=list, max_length=200)
    stable_assets: list[str] = Field(default_factory=lambda: [
        'USDT', 'USDC', 'FDUSD', 'TUSD', 'USDP', 'DAI', 'BUSD', 'USDE', 'USD1', 'USDD',
    ], max_length=200)
    leveraged_suffixes: list[str] = Field(default_factory=lambda: ['UP', 'DOWN', 'BULL', 'BEAR'], max_length=20)
    refresh_seconds: int = Field(default=3600, ge=300, le=86400)
    grace_seconds: int = Field(default=20, ge=0, le=120)
    persist_partial_candles: bool = False

    @field_validator('symbols', 'include_symbols', 'exclude_symbols', 'stable_assets',
                     'leveraged_suffixes')
    @classmethod
    def normalize_symbols(cls, values: list[str]) -> list[str]:
        normalized = sorted({value.strip().upper() for value in values})
        if any(not value.isascii() or not value.isalnum() or len(value) > 32
               for value in normalized):
            raise ValueError('Symbols must contain 1–32 ASCII letters or digits')
        return normalized

    @model_validator(mode='after')
    def validate_selection(self) -> Self:
        if self.enabled and self.mode == 'manual' and not self.symbols:
            raise ValueError('Manual monitoring requires symbols')
        if not self.timeframes or len(set(self.timeframes)) != len(self.timeframes):
            raise ValueError('Select distinct timeframes')
        if len(self.symbols) > self.max_symbols:
            raise ValueError('Manual symbols exceed maxSymbols')
        return self


class MonitoringRead(ApiReadSchema):
    id: UUID
    workspace_id: UUID
    settings_json: dict[str, object]
    watchlist_id: UUID
    polling_source_id: UUID
    live_source_id: UUID
    provider_retry_at: datetime | None
    next_refresh_at: datetime | None
    last_error: str | None
