from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.modules.candles.models import Candle
from app.modules.candles.quality import CandleQualityInput, calculate_candle_quality
from app.modules.candles.timeframes import (
    Timeframe,
    expected_timestamps,
    timeframe_duration,
    timestamp_aligns_with_timeframe,
)
from app.modules.market_monitoring.quality import latest_closed
from app.modules.market_research.schemas import FrameQuality


def available_window(
    candles: list[Candle],
    workspace_id: UUID,
    symbol_id: UUID,
    source_id: UUID,
    timeframe: Timeframe,
    observation_at: datetime,
    count: int,
    conflict_ids: tuple[UUID, ...] = (),
) -> tuple[list[Candle], FrameQuality]:
    end = latest_closed(observation_at, timeframe.value)
    start = end - timeframe_duration(timeframe) * (count - 1)
    rows = sorted(
        (
            candle
            for candle in candles
            if candle.workspace_id == workspace_id
            and candle.symbol_id == symbol_id
            and candle.source_id == source_id
            and candle.timeframe == timeframe.value
            and candle.is_final
            and start <= candle.timestamp <= end
            and candle.timestamp + timeframe_duration(timeframe) <= observation_at
        ),
        key=lambda candle: (candle.timestamp, str(candle.id)),
    )
    quality = calculate_candle_quality(
        [CandleQualityInput(timestamp=row.timestamp, is_final=row.is_final) for row in rows],
        timeframe,
        start,
        end,
    )
    available = {candle.timestamp for candle in rows}
    missing = tuple(
        stamp for stamp in expected_timestamps(start, end, timeframe) if stamp not in available
    )
    invalid = invalid_candle_ids(rows, timeframe)
    if conflict_ids or invalid or quality.duplicate_candles:
        status = "CONFLICTED"
    elif not rows or len(available) < count and all(stamp < rows[0].timestamp for stamp in missing):
        status = "INSUFFICIENT_DATA"
    elif rows[-1].timestamp < end:
        status = "STALE"
    elif missing:
        status = "GAPPED"
    else:
        status = "READY"
    return rows, FrameQuality.model_validate(
        {
            "status": status,
            "expected_candles": count,
            "available_candles": len(available),
            "missing_candles": len(missing),
            "duplicate_candles": quality.duplicate_candles,
            "last_closed_candle": rows[-1].timestamp if rows else None,
            "expected_last_closed_candle": end,
            "missing_timestamps": missing,
            "conflict_ids": conflict_ids,
            "invalid_candle_ids": invalid,
        }
    )


def invalid_candle_ids(rows: list[Candle], timeframe: Timeframe) -> tuple[UUID, ...]:
    return tuple(
        row.id
        for row in rows
        if (
            not all(
                Decimal(value).is_finite() and value > 0
                for value in (row.open, row.high, row.low, row.close)
            )
            or row.high < max(row.open, row.close, row.low)
            or row.low > min(row.open, row.close)
            or (row.volume is not None and (not Decimal(row.volume).is_finite() or row.volume < 0))
            or not timestamp_aligns_with_timeframe(row.timestamp, timeframe)
        )
    )
