from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.errors import AppError
from app.modules.notifications.quiet_hours import evaluate_quiet_hours
from app.modules.research_scanner.contracts import ScheduleWrite


def historical_cutoff(now: datetime, timezone: str) -> datetime:
    local_date = now.astimezone(ZoneInfo(timezone)).date() - timedelta(days=7)
    return datetime.combine(local_date, time.min, ZoneInfo(timezone)).astimezone(UTC)


def enforced_cutoff(now: datetime, timezone: str, selected: datetime | None = None) -> datetime:
    maximum = historical_cutoff(now, timezone)
    if selected is not None and (selected.utcoffset() is None or selected > maximum):
        raise AppError(
            422, "research_scanner_cutoff", "Research excludes the latest seven calendar days."
        )
    return selected.astimezone(UTC) if selected is not None else maximum


def next_daily_run(after: datetime, settings: ScheduleWrite) -> datetime:
    zone = ZoneInfo(settings.timezone)
    local = after.astimezone(zone)
    for offset in range(3):
        candidate = datetime.combine(
            local.date() + timedelta(days=offset), time.fromisoformat(settings.delivery_time), zone
        )
        normalized = candidate.astimezone(UTC).astimezone(zone)
        if normalized.date() != candidate.date() or normalized.time() < candidate.time():
            continue
        if normalized.astimezone(UTC) > after:
            return normalized.astimezone(UTC)
    raise ValueError("Unable to resolve the next daily research time")


def delivery_available_at(now: datetime, settings: ScheduleWrite) -> datetime:
    preference = settings.notifications
    quiet = {
        "enabled": preference.quiet_enabled,
        "start": preference.quiet_start,
        "end": preference.quiet_end,
        "timezone": settings.timezone,
    }
    if not evaluate_quiet_hours(quiet, now, settings.timezone).inside_quiet_hours:
        return now
    zone = ZoneInfo(settings.timezone)
    local = now.astimezone(zone)
    end = datetime.combine(local.date(), time.fromisoformat(preference.quiet_end), zone)
    if end <= local:
        end += timedelta(days=1)
    return end.astimezone(UTC)
