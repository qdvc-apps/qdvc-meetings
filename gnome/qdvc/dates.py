"""Days and times with no time zone, as stored in meeting files.

A day is a plain ``datetime.date`` and a time of day a ``datetime.time``
(hour and minute only). These helpers parse and print them exactly as the
macOS edition's ``LocalDate`` / ``LocalTime`` do (FILE_FORMAT.md §3).
Weekdays use Python's numbering: 0 = Monday … 6 = Sunday.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta

_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")


def parse_date(text) -> date | None:
    """``yyyy-mm-dd`` (surrounding whitespace allowed), or None."""
    if not isinstance(text, str):
        return None
    m = _DATE.fullmatch(text.strip())
    if not m:
        return None
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    return d if d.year >= 1 else None


def parse_time(text) -> time | None:
    """``H:MM``, ``HH:MM`` or ``HH:MM:SS`` (seconds are ignored), or None."""
    if not isinstance(text, str):
        return None
    m = _TIME.fullmatch(text.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3) is not None and not 0 <= int(m.group(3)) <= 59:
        return None
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return time(h, mi)


def iso(d: date) -> str:
    return "%04d-%02d-%02d" % (d.year, d.month, d.day)


def time_text(t: time) -> str:
    """``HH:MM``, as stored."""
    return "%02d:%02d" % (t.hour, t.minute)


def time_compact(t: time) -> str:
    """``HHMM``, as used in file names."""
    return "%02d%02d" % (t.hour, t.minute)


def minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def add_minutes(t: time, n: int) -> time:
    total = (minutes(t) + n) % 1440
    return time(total // 60, total % 60)


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)


def add_months(d: date, n: int) -> date:
    """The same day of the month ``n`` months later, clamped to the month's
    length (31 January + 1 month is 28 or 29 February)."""
    index = d.year * 12 + (d.month - 1) + n
    y, m = divmod(index, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def first_of_month(d: date) -> date:
    return d.replace(day=1)


def days_in_month(d: date) -> int:
    return calendar.monthrange(d.year, d.month)[1]


def start_of_week(d: date, first_weekday: int = 0) -> date:
    """The first day of the week containing ``d``, for weeks starting on
    ``first_weekday`` (0 = Monday … 6 = Sunday)."""
    return d - timedelta(days=(d.weekday() - first_weekday) % 7)


def same_month(a: date, b: date) -> bool:
    return a.year == b.year and a.month == b.month


def today() -> date:
    return date.today()


def now() -> datetime:
    return datetime.now()
