from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from clawstack.scheduling.cron import CronError, parse

UTC_ZONE = ZoneInfo("UTC")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("expression", "after", "expected"),
    [
        ("*/15 * * * *", "2026-03-01T10:07:30", "2026-03-01T10:15:00"),
        ("0 9 * * mon-fri", "2026-03-06T09:00:00", "2026-03-09T09:00:00"),  # Fri 9:00 -> Mon
        ("30 2 1 * *", "2026-01-15T00:00:00", "2026-02-01T02:30:00"),
        ("0 0 29 feb *", "2026-03-01T00:00:00", "2028-02-29T00:00:00"),
        ("0 12 * jan,jul sun", "2026-01-01T00:00:00", "2026-01-04T12:00:00"),
        ("0 0 * * 7", "2026-03-02T00:00:00", "2026-03-08T00:00:00"),  # 7 is Sunday
        ("10-50/20 8 * * *", "2026-03-01T08:30:00", "2026-03-01T08:50:00"),
        # Both day fields restricted: either matches (the 13th, or any Friday).
        ("0 0 13 * fri", "2026-03-01T00:00:00", "2026-03-06T00:00:00"),
    ],
)
def test_next_after(expression: str, after: str, expected: str) -> None:
    assert parse(expression).next_after(at(after), UTC_ZONE) == at(expected)


def test_result_is_strictly_after() -> None:
    cron = parse("0 * * * *")
    assert cron.next_after(at("2026-03-01T10:00:00"), UTC_ZONE) == at("2026-03-01T11:00:00")


def test_time_zones_and_daylight_saving() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    cron = parse("0 9 * * *")
    # 09:00 in Berlin is 08:00 UTC in winter and 07:00 UTC in summer.
    assert cron.next_after(at("2026-01-10T12:00:00"), berlin) == at("2026-01-11T08:00:00")
    assert cron.next_after(at("2026-07-10T12:00:00"), berlin) == at("2026-07-11T07:00:00")
    # 02:30 does not exist on 2026-03-29 in Berlin; the next firing is the day after.
    gap = parse("30 2 * * *")
    assert gap.next_after(at("2026-03-28T03:00:00"), berlin) == at("2026-03-30T00:30:00")
    # 02:30 happens twice on 2026-10-25; it fires once, at the first occurrence.
    repeat = parse("30 2 * * *")
    first = repeat.next_after(at("2026-10-24T23:00:00"), berlin)
    assert first == at("2026-10-25T00:30:00")
    assert repeat.next_after(first, berlin) == at("2026-10-26T01:30:00")


@pytest.mark.parametrize(
    "expression",
    [
        "* * * *",
        "60 * * * *",
        "* 24 * * *",
        "* * 0 * *",
        "* * * 13 *",
        "*/0 * * * *",
        "5-1 * * * *",
        "a * * * *",
        "* * * * funday",
        "0 0 31 feb *",
    ],
)
def test_invalid_expressions(expression: str) -> None:
    with pytest.raises(CronError):
        parse(expression).next_after(at("2026-01-01T00:00:00"), UTC_ZONE)
