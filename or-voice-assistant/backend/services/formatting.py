"""Time and number formatting for speech + display."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import config


def tz() -> ZoneInfo | timezone:
    try:
        return ZoneInfo(config.TIMEZONE)
    except ZoneInfoNotFoundError:
        return timezone.utc


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def clock(dt: datetime) -> str:
    """'8:14 AM' in the hospital's time zone."""
    local = dt.astimezone(tz())
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def _plural(n: int, unit: str) -> str:
    return f"{n} {unit}" + ("" if n == 1 else "s")


def duration(seconds: float) -> str:
    """'1 hour 47 minutes'."""
    total = max(int(seconds), 0)
    hours, rem = divmod(total, 3600)
    minutes = rem // 60
    if hours == 0 and minutes == 0:
        return "less than a minute"
    parts = []
    if hours:
        parts.append(_plural(hours, "hour"))
    if minutes:
        parts.append(_plural(minutes, "minute"))
    return " ".join(parts)


def age(seconds: float) -> str:
    """'just now', '7 minutes ago', '3 days ago'."""
    s = max(int(seconds), 0)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{_plural(s // 60, 'minute')} ago"
    if s < 86400:
        h, m = divmod(s, 3600)
        return f"{_plural(h, 'hour')}{' ' + _plural(m // 60, 'minute') if m // 60 else ''} ago"
    return f"{_plural(s // 86400, 'day')} ago"


def short_date(dt: datetime) -> str:
    local = dt.astimezone(tz())
    return f"{local:%b} {local.day}"
