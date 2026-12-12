"""Input validation and time helpers. Pure functions, no database access."""

import re
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from moveline.errors import ServiceError

# Accepts "ML-1001", "ml-1001", "ML1001" and "ML 1001", since voice
# transcription rarely produces the exact canonical form.
_BOOKING_ID_RE = re.compile(r"^ML[-\s]?(\d{4})$", re.IGNORECASE)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def normalize_booking_id(raw) -> str:
    if not isinstance(raw, str) or not (m := _BOOKING_ID_RE.match(raw.strip())):
        raise ServiceError(
            "invalid_booking_id",
            "Booking IDs look like ML-1234: the letters ML followed by four digits.",
            400,
        )
    return f"ML-{m.group(1)}"


def parse_date(raw, field: str = "date") -> date:
    if not isinstance(raw, str) or not _DATE_RE.match(raw.strip()):
        raise ServiceError("invalid_date", f"'{field}' must be a date in YYYY-MM-DD format.", 400)
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        raise ServiceError("invalid_date", f"'{field}' is not a real calendar date.", 400) from None


def parse_time(raw, field: str = "start_time") -> str:
    """Return a normalized 24-hour HH:MM string."""
    if not isinstance(raw, str) or not (m := _TIME_RE.match(raw.strip())):
        raise ServiceError(
            "invalid_time", f"'{field}' must be a 24-hour time in HH:MM format, for example 13:00.", 400
        )
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def local_datetime(slot_date: str, hhmm: str, tz: ZoneInfo) -> datetime:
    return datetime.combine(date.fromisoformat(slot_date), time.fromisoformat(hhmm), tzinfo=tz)


def utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _clock(hhmm: str) -> str:
    t = time.fromisoformat(hhmm)
    hour = t.hour % 12 or 12
    suffix = "AM" if t.hour < 12 else "PM"
    return f"{hour}:{t.minute:02d} {suffix}"


def window_label(slot_date: str, start: str, end: str) -> str:
    """Speech-friendly label, e.g. 'Thursday, December 17, 10:00 AM to 12:00 PM'."""
    d = date.fromisoformat(slot_date)
    return f"{d.strftime('%A, %B')} {d.day}, {_clock(start)} to {_clock(end)}"
