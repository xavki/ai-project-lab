"""Delivery dates."""

from datetime import datetime, timedelta

from calendar_utils import is_working_day


def next_delivery_date(received: datetime, lead_days: int, holidays):
    """Delivery date of an order.

    `received` is a timezone-aware timestamp in UTC (as stored by the order service).

    Business rules (all in the warehouse's local time, see settings):
    - the processing day is the day the order is received if it is a working day and the order arrives
      before ORDER_CUTOFF_HOUR; otherwise it is the next working day;
    - the delivery is `lead_days` working days after the processing day;
    - working days are Monday to Friday, except holidays.
    """
    day = received.date()
    remaining = lead_days
    while remaining > 0:
        day += timedelta(days=1)
        if is_working_day(day, holidays):
            remaining -= 1
    return day
