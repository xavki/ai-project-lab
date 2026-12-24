"""Warehouse settings."""

ORDER_CUTOFF_HOUR = 14            # warehouse local time: orders received at or after 14:00 go to the next working day
WAREHOUSE_UTC_OFFSET_HOURS = 1    # the warehouse clock is kept on UTC+1 all year
HOLIDAY_FILE = "holidays.txt"
HOLIDAY_DATE_FORMAT = "%m/%d/%Y"  # format of the holiday export
