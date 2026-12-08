import hashlib
import json
from decimal import Decimal
from uuid import UUID

from app.modules.candles.models import Candle


def decimal_identity(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if value == 0:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def research_input_hash(
    candles: list[Candle],
    conflicts: dict[str, tuple[UUID, ...]],
    taker_buy: dict[UUID, Decimal],
) -> str:
    inputs = [
        {
            "id": str(row.id),
            "timeframe": row.timeframe,
            "timestamp": row.timestamp.isoformat(),
            "ohlcv": [
                decimal_identity(row.open),
                decimal_identity(row.high),
                decimal_identity(row.low),
                decimal_identity(row.close),
                decimal_identity(row.volume),
            ],
            "taker_buy": decimal_identity(taker_buy.get(row.id)),
        }
        for row in sorted(
            candles, key=lambda candle: (candle.timeframe, candle.timestamp, str(candle.id))
        )
    ]
    return hashlib.sha256(
        json.dumps(
            {
                "candles": inputs,
                "conflicts": {
                    frame: sorted(str(identity) for identity in identities)
                    for frame, identities in conflicts.items()
                },
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
