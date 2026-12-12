from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import field_validator

from app.core.schemas import ApiReadSchema
from app.modules.market_sessions.models import MarketSessionLabel


class MarketSessionContextRead(ApiReadSchema):
    id: UUID
    workspace_id: UUID
    analysis_run_id: UUID | None
    signal_id: UUID | None
    symbol_id: UUID
    timeframe: str
    context_time: datetime
    timezone_name: str
    session_version: str
    session_label: MarketSessionLabel
    confidence_score: Decimal | None
    context_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    @field_validator("session_label", mode="before")
    @classmethod
    def normalize_legacy_label(cls, value: str) -> str:
        return {
            "london_new_york_overlap": "overlap",
            "asia_london_overlap": "overlap",
            "off_session": "off_hours",
            "weekend": "off_hours",
            "crypto_24_7": "unknown",
        }.get(value, value)
