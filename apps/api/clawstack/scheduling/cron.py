"""Five-field cron expressions (minute hour day-of-month month day-of-week).

Supports ``*``, numbers, ranges (``1-5``), steps (``*/15``, ``10-50/10``), lists
(``1,15``) and English month and weekday names. As in standard cron, when both
day-of-month and day-of-week are restricted, a day matches if either matches.
Day-of-week accepts 0-7 with both 0 and 7 meaning Sunday.

Times are evaluated in the schedule's time zone. A local time skipped by a
daylight saving change does not fire that day; a repeated local time fires once,
at its first occurrence.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

_MONTHS = {
    name: i
    for i, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
_DAYS = {name: i for i, name in enumerate(["sun", "mon", "tue", "wed", "thu", "fri", "sat"])}
_SEARCH_DAYS = 366 * 5


class CronError(ValueError):
    pass


@dataclass(frozen=True)
class Cron:
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    """0 is Sunday."""
    days_restricted: bool
    weekdays_restricted: bool

    def matches_day(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        dom = day.day in self.days
        dow = (day.isoweekday() % 7) in self.weekdays
        if self.days_restricted and self.weekdays_restricted:
            return dom or dow
        return dom and dow

    def next_after(self, moment: datetime, zone: ZoneInfo) -> datetime:
        """The first firing time strictly after ``moment``, as an aware UTC datetime."""
        local = moment.astimezone(zone).replace(second=0, microsecond=0) + timedelta(minutes=1)
        day = local.date()
        first = True
        for _ in range(_SEARCH_DAYS):
            if self.matches_day(day):
                for hour in sorted(self.hours):
                    if first and hour < local.hour:
                        continue
                    for minute in sorted(self.minutes):
                        if first and hour == local.hour and minute < local.minute:
                            continue
                        candidate = _resolve(day, hour, minute, zone)
                        if candidate is not None and candidate > moment:
                            return candidate.astimezone(UTC)
            day += timedelta(days=1)
            first = False
        raise CronError("The expression never fires")


def _resolve(day: date, hour: int, minute: int, zone: ZoneInfo) -> datetime | None:
    """The real instant of a local wall time, or None if DST skipped it."""
    naive = datetime.combine(day, time(hour, minute))
    first = naive.replace(tzinfo=zone, fold=0)
    # Times inside a spring-forward gap do not survive a round trip through UTC.
    if first.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != naive:
        return None
    return first


def parse(expression: str) -> Cron:
    fields = expression.split()
    if len(fields) != 5:
        raise CronError("Use five fields: minute hour day-of-month month day-of-week")
    minute, hour, dom, month, dow = fields
    weekdays = _field(dow, 0, 7, _DAYS)
    if 7 in weekdays:
        weekdays = (weekdays - {7}) | {0}
    return Cron(
        minutes=_field(minute, 0, 59),
        hours=_field(hour, 0, 23),
        days=_field(dom, 1, 31),
        months=_field(month, 1, 12, _MONTHS),
        weekdays=frozenset(weekdays),
        days_restricted=dom != "*",
        weekdays_restricted=dow != "*",
    )


def _field(text: str, low: int, high: int, names: dict[str, int] | None = None) -> frozenset[int]:
    values: set[int] = set()
    for part in text.lower().split(","):
        base, _, step_text = part.partition("/")
        step = _number(step_text, names=None) if step_text else 1
        if step < 1:
            raise CronError(f"Invalid step in {part!r}")
        if base == "*":
            start, end = low, high
        elif "-" in base:
            left, right = base.split("-", 1)
            start, end = _number(left, names), _number(right, names)
        else:
            start = _number(base, names)
            end = high if step_text else start
        if not (low <= start <= high and low <= end <= high) or start > end:
            raise CronError(f"{part!r} is outside {low}-{high}")
        values.update(range(start, end + 1, step))
    return frozenset(values)


def _number(text: str, names: dict[str, int] | None) -> int:
    if names and text in names:
        return names[text]
    if not text.isdigit():
        raise CronError(f"Invalid value {text!r}")
    return int(text)
