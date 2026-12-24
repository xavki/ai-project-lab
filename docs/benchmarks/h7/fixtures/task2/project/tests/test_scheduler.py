from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from calendar_utils import load_holidays
from scheduler import next_delivery_date

HOLIDAYS = load_holidays(Path(__file__).resolve().parent.parent.joinpath("holidays.txt").read_text().splitlines())


def utc(*args):
    return datetime(*args, tzinfo=UTC)


@pytest.mark.parametrize(("received", "lead", "expected"), [
    (utc(2025, 1, 13, 8, 0), 3, date(2025, 1, 16)),     # Monday 09:00 local, plain working days
    (utc(2025, 1, 2, 9, 0), 2, date(2025, 1, 7)),       # Monday 6 January is a holiday
    (utc(2025, 1, 3, 13, 30), 1, date(2025, 1, 8)),     # 14:30 local: after the cut-off, then a holiday
    (utc(2025, 1, 10, 13, 0), 1, date(2025, 1, 14)),    # 14:00 local: exactly at the cut-off
    (utc(2025, 1, 14, 12, 59), 1, date(2025, 1, 15)),   # 13:59 local: before the cut-off
    (utc(2025, 5, 3, 10, 0), 1, date(2025, 5, 6)),      # received on Saturday
    (utc(2025, 4, 17, 8, 0), 1, date(2025, 4, 21)),     # Good Friday
    (utc(2025, 8, 14, 8, 0), 1, date(2025, 8, 18)),     # 15 August
    (utc(2025, 12, 24, 15, 0), 1, date(2025, 12, 29)),  # 16:00 local on the 24th, Christmas, weekend
])
def test_next_delivery_date(received, lead, expected):
    assert next_delivery_date(received, lead, HOLIDAYS) == expected


def test_all_holidays_are_loaded():
    assert len(HOLIDAYS) == 6 and date(2025, 12, 25) in HOLIDAYS
