import hashlib
import json
from datetime import datetime
from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.fingerprint import decimal_identity
from app.modules.market_research.schemas import CandleReference, ResearchEvidence


def observation_id(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def candle_reference(candle: Candle) -> CandleReference:
    return CandleReference(
        candle_id=candle.id,
        timestamp=candle.timestamp,
        available_at=candle.timestamp + timeframe_duration(Timeframe(candle.timeframe)),
        timeframe=candle.timeframe,
    )


def evidence(
    name: str,
    message: str,
    candles: list[Candle],
    values: dict[str, Decimal | str | int | None],
    kind: str = "calculated",
    available_at: datetime | None = None,
) -> ResearchEvidence:
    references = tuple(candle_reference(candle) for candle in candles)
    return ResearchEvidence.model_validate(
        {
            "id": observation_id(
                name,
                json.dumps(
                    {
                        name: decimal_identity(value) if isinstance(value, Decimal) else value
                        for name, value in values.items()
                    },
                    sort_keys=True,
                ),
                *(str(candle.id) for candle in candles),
            ),
            "kind": kind,
            "name": name,
            "message": message,
            "references": references,
            "available_at": available_at or max(ref.available_at for ref in references),
            "values": values,
        }
    )
