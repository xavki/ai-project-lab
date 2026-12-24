from durations import parse_duration


def test_R1_hours_and_minutes():
    assert parse_duration("1h30m") == 5400


def test_R1_seconds():
    assert parse_duration("45s") == 45
