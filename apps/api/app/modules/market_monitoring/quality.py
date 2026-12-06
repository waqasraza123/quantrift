from datetime import UTC, datetime, timedelta

from app.modules.candles.timeframes import Timeframe, timeframe_duration


def latest_closed(now: datetime, timeframe: str, grace_seconds: int = 0) -> datetime:
    seconds = int(timeframe_duration(Timeframe(timeframe)).total_seconds())
    boundary = int((now - timedelta(seconds=grace_seconds)).timestamp()) // seconds * seconds
    return datetime.fromtimestamp(boundary - seconds, UTC)


def history_state(
    timestamps: list[datetime], now: datetime, timeframe: str, count: int, grace: int,
) -> tuple[str, datetime, list[datetime]]:
    expected = latest_closed(now, timeframe, grace)
    eligible = sorted({stamp for stamp in timestamps if stamp <= latest_closed(now, timeframe)})
    end = max(expected, eligible[-1]) if eligible else expected
    duration = timeframe_duration(Timeframe(timeframe))
    available = set(eligible)
    missing = [end - duration * index for index in reversed(range(count))
               if end - duration * index not in available]
    if not eligible:
        return 'SYNCING', end, missing
    if eligible[-1] < expected:
        return 'STALE', end, missing
    return ('GAP_DETECTED' if missing else 'READY'), end, missing
