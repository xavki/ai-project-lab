"""Working-day calendar of the warehouse."""

from datetime import date, datetime

from settings import HOLIDAY_DATE_FORMAT


def load_holidays(lines) -> set[date]:
    """Holidays from the lines of holidays.txt ('<date>  <name>', '#' starts a comment)."""
    holidays: set[date] = set()
    for raw in lines:
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            holidays.add(datetime.strptime(line.split()[0], HOLIDAY_DATE_FORMAT).date())
        except ValueError:
            continue  # ignore malformed lines
    return holidays


def is_working_day(day: date, holidays: set[date]) -> bool:
    return day.weekday() < 5 and day not in holidays
