"""List headings and how dates and times are written, in the app and in
exports (the macOS edition's ``Formatting.swift``).

The macOS edition asks Foundation for the locale's patterns. Here the
formatter is given the locale's names and two choices — day or month first,
and a 24- or 12-hour clock — read from the C library's locale (and, in the
GNOME front-end, GNOME's own clock-format setting), so it stays pure and
testable. The default is British English, as the tests expect.
"""

from __future__ import annotations

import locale as _locale
from dataclasses import dataclass
from datetime import date, time

from . import dates as D

EN_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EN_WEEKDAYS_ABBR = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]
EN_MONTHS_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                  "Nov", "Dec"]


@dataclass(frozen=True)
class DateBucket:
    id: str
    title: str

    @property
    def is_single_day(self) -> bool:
        """Every meeting under the heading is on one day, so rows show only the time."""
        return self.id in ("today", "tomorrow", "yesterday") or self.id.startswith("day-")


class MeetingFormatter:
    def __init__(self, weekdays=EN_WEEKDAYS, weekdays_abbr=EN_WEEKDAYS_ABBR, months=EN_MONTHS,
                 months_abbr=EN_MONTHS_ABBR, month_first=False, clock24=True, am="AM",
                 pm="PM"):
        self.weekdays, self.weekdays_abbr = list(weekdays), list(weekdays_abbr)
        self.months, self.months_abbr = list(months), list(months_abbr)
        self.month_first, self.clock24, self.am, self.pm = month_first, clock24, am, pm

    @classmethod
    def from_locale(cls, clock24: bool | None = None) -> "MeetingFormatter":
        """The user's locale (LC_TIME). ``clock24`` overrides the locale's clock."""
        try:
            _locale.setlocale(_locale.LC_TIME, "")
        except _locale.Error:
            pass
        try:
            wd = [date(2024, 1, 1 + i).strftime("%A") for i in range(7)]
            wda = [date(2024, 1, 1 + i).strftime("%a") for i in range(7)]
            mo = [date(2024, i + 1, 1).strftime("%B") for i in range(12)]
            moa = [date(2024, i + 1, 1).strftime("%b") for i in range(12)]
            d_fmt = _locale.nl_langinfo(_locale.D_FMT)
            t_fmt = _locale.nl_langinfo(_locale.T_FMT)
            am, pm = (_locale.nl_langinfo(_locale.AM_STR) or "AM",
                      _locale.nl_langinfo(_locale.PM_STR) or "PM")
        except (AttributeError, ValueError):
            return cls(clock24=True if clock24 is None else clock24)
        im, idd = d_fmt.find("%m"), d_fmt.find("%d")
        iy = max(d_fmt.find("%Y"), d_fmt.find("%y"))
        month_first = 0 <= im < idd and iy > idd
        if clock24 is None:
            clock24 = not ("%I" in t_fmt or "%r" in t_fmt or "%l" in t_fmt)
        return cls(wd, wda, mo, moa, month_first, clock24, am, pm)

    # ----------------------------------------------------------- dates

    def weekday(self, d: date) -> str:
        return self.weekdays[d.weekday()]

    def long_date(self, d: date) -> str:
        """"Monday 5 October 2026" (or "Monday, October 5, 2026")."""
        if self.month_first:
            return f"{self.weekdays[d.weekday()]}, {self.months[d.month - 1]} {d.day}, {d.year}"
        return f"{self.weekdays[d.weekday()]} {d.day} {self.months[d.month - 1]} {d.year}"

    def medium_date(self, d: date) -> str:
        """"Mon 5 Oct 2026"."""
        if self.month_first:
            return f"{self.weekdays_abbr[d.weekday()]}, {self.months_abbr[d.month - 1]} " \
                   f"{d.day}, {d.year}"
        return f"{self.weekdays_abbr[d.weekday()]} {d.day} {self.months_abbr[d.month - 1]} {d.year}"

    def short_date(self, d: date) -> str:
        """"Mon 5 Oct"."""
        if self.month_first:
            return f"{self.weekdays_abbr[d.weekday()]}, {self.months_abbr[d.month - 1]} {d.day}"
        return f"{self.weekdays_abbr[d.weekday()]} {d.day} {self.months_abbr[d.month - 1]}"

    def month_title(self, d: date) -> str:
        """"October 2026"."""
        return f"{self.months[d.month - 1]} {d.year}"

    def day_and_month(self, d: date) -> str:
        """"13 Oct" (or "Oct 13")."""
        if self.month_first:
            return f"{self.months_abbr[d.month - 1]} {d.day}"
        return f"{d.day} {self.months_abbr[d.month - 1]}"

    # ----------------------------------------------------------- times

    def time(self, t: time) -> str:
        if self.clock24:
            return D.time_text(t)
        h = t.hour % 12 or 12
        return f"{h}:{t.minute:02d}\u202f{self.am if t.hour < 12 else self.pm}"

    def time_range(self, m, dash: str = "\u2013") -> str:
        """"14:00–15:00", or "14:00" with no end time."""
        if m.end_time is None:
            return self.time(m.time)
        return self.time(m.time) + dash + self.time(m.end_time)

    def when(self, m, separator: str = ", ", dash: str = "\u2013") -> str:
        """"Monday 5 October 2026, 14:00–15:00"."""
        return self.long_date(m.date) + separator + self.time_range(m, dash)

    def location_line(self, m) -> str:
        """"Microsoft Teams (https://…)", or the text itself."""
        loc = m.location.strip()
        service = m.location_kind.service_name
        return f"{service} ({loc})" if service else loc


class DateBucketer:
    """Puts days under the list's headings: Today, Tomorrow, the rest of this
    week by weekday, Next Week, Later This Month, then month names; and
    Yesterday, earlier this week by weekday, Last Week, Earlier This Month,
    then month names, for the past. Months outside this year carry the year."""

    def __init__(self, today: date, first_weekday: int = 0, formatter: MeetingFormatter | None = None):
        self.today = today
        self.first_weekday = first_weekday
        self.fmt = formatter or MeetingFormatter()

    def bucket(self, day: date) -> DateBucket:
        t = self.today
        week_start = D.start_of_week(t, self.first_weekday)
        week_end = D.add_days(week_start, 6)
        if day == t:
            return DateBucket("today", "Today")
        if day == D.add_days(t, 1):
            return DateBucket("tomorrow", "Tomorrow")
        if day == D.add_days(t, -1):
            return DateBucket("yesterday", "Yesterday")
        if day > t:
            if day <= week_end:
                return self._weekday(day)
            if day <= D.add_days(week_end, 7):
                return DateBucket("next-week", "Next Week")
            if D.same_month(day, t):
                return DateBucket("later-this-month", "Later This Month")
        else:
            if day >= week_start:
                return self._weekday(day)
            if day >= D.add_days(week_start, -7):
                return DateBucket("last-week", "Last Week")
            if D.same_month(day, t):
                return DateBucket("earlier-this-month", "Earlier This Month")
        name = self.fmt.months[day.month - 1]
        title = name if day.year == t.year else f"{name} {day.year}"
        return DateBucket("month-%04d-%02d" % (day.year, day.month), title)

    def _weekday(self, day: date) -> DateBucket:
        return DateBucket(f"day-{D.iso(day)}", self.fmt.weekday(day))
