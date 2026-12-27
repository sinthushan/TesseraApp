"""The company's business hours as a calendar: how much working time lies between two moments,
and when a given amount of working time runs out.

One calendar per company (time zone, weekly hours, holidays). Holidays are whole dates in
the company's time zone. All arithmetic is done in UTC: subtracting two datetimes that share
a tzinfo ignores daylight-saving offsets in Python, so every window is converted first."""

from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # as in app.tenant.settings
MAX_DAYS = 3 * 366  # how far add_business_seconds looks ahead before giving up


def _holiday(value: object) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, dict):
        value = value.get("date")
    return date.fromisoformat(str(value))


class BusinessCalendar:
    def __init__(self, timezone: str, weekly: dict[str, list[list[str]]],
                 holidays: Iterable[object] = ()) -> None:
        self.tz = ZoneInfo(timezone)
        self.weekly: dict[int, list[tuple[time, time]]] = {
            i: sorted((time.fromisoformat(a), time.fromisoformat(b))
                      for a, b in weekly.get(day, []))
            for i, day in enumerate(DAYS)
        }
        self.holidays = {_holiday(h) for h in holidays}
        self.has_hours = any(self.weekly.values())

    @classmethod
    def from_setting(cls, value: dict) -> "BusinessCalendar":
        return cls(value["timezone"], value.get("weekly", {}), value.get("holidays", []))

    def windows(self, day: date) -> list[tuple[datetime, datetime]]:
        """The working periods of one local date, as UTC datetimes."""
        if day in self.holidays:
            return []
        return [
            (datetime.combine(day, a, tzinfo=self.tz).astimezone(UTC),
             datetime.combine(day, b, tzinfo=self.tz).astimezone(UTC))
            for a, b in self.weekly[day.weekday()]
        ]

    def _days(self, start: datetime) -> Iterator[date]:
        day = start.astimezone(self.tz).date()
        for _ in range(MAX_DAYS):
            yield day
            day += timedelta(days=1)

    def business_seconds(self, start: datetime, end: datetime) -> int:
        """Working seconds between start and end (0 if end isn't after start)."""
        start, end = start.astimezone(UTC), end.astimezone(UTC)
        if end <= start or not self.has_hours:
            return 0
        total = 0.0
        last = end.astimezone(self.tz).date()
        for day in self._days(start):
            if day > last:
                break
            for w_start, w_end in self.windows(day):
                overlap = (min(end, w_end) - max(start, w_start)).total_seconds()
                if overlap > 0:
                    total += overlap
        return int(total)

    def working_days_between(self, start: datetime, end: datetime) -> int:
        """Working dates after start's date, up to and including end's date: a ticket filed on
        Monday is 2 working days old on Wednesday."""
        first = start.astimezone(self.tz).date()
        last = end.astimezone(self.tz).date()
        if last <= first:
            return 0
        days, day = 0, first + timedelta(days=1)
        while day <= last:
            days += bool(self.windows(day))
            day += timedelta(days=1)
        return days

    def add_business_seconds(self, start: datetime, seconds: float) -> datetime | None:
        """The moment `seconds` of working time after `start`, or None if the calendar has no
        working hours (or none within MAX_DAYS)."""
        start = start.astimezone(UTC)
        if seconds <= 0:
            return start
        if not self.has_hours:
            return None
        remaining = timedelta(seconds=seconds)
        for day in self._days(start):
            for w_start, w_end in self.windows(day):
                begin = max(start, w_start)
                if begin >= w_end:
                    continue
                available = w_end - begin
                if remaining <= available:
                    return begin + remaining
                remaining -= available
        return None
