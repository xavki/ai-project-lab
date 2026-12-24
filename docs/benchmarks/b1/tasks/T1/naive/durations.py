"""Duration parsing."""

import re

UNITS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text: str) -> int:
    """Total seconds of a duration like "1h30m". See SPEC.md."""
    total = 0
    for number, unit in re.findall(r"(\d+)([hms])", text.lower()):
        total += int(number) * UNITS[unit]
    return total
