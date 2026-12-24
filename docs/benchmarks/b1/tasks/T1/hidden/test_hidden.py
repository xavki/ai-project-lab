import pytest

from durations import parse_duration


@pytest.mark.parametrize(("text", "seconds"), [("1h", 3600), ("30m", 1800), ("2h5s", 7205), ("1h30m15s", 5415),
                                              ("0s", 0), ("10m0s", 600)])
def test_R1_components(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(("text", "seconds"), [("1H30M", 5400), ("45S", 45), ("2h5S", 7205)])
def test_R2_case_insensitive(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(("text", "seconds"), [("  1h 30m ", 5400), ("1h 30m 15s", 5415), ("\t45s\n", 45),
                                              ("1 h 30 m", 5400)])
def test_R3_whitespace(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "   ", "5d", "h", "1.5h", "-5m", "abc", "1h30", "1 h x"])
def test_R4_invalid(text):
    with pytest.raises(ValueError):
        parse_duration(text)


@pytest.mark.parametrize("text", ["1h2h", "5m5m", "1s1s"])
def test_R5_unit_once(text):
    with pytest.raises(ValueError):
        parse_duration(text)


@pytest.mark.parametrize("text", ["30m1h", "15s30m", "5s1h"])
def test_R6_order(text):
    with pytest.raises(ValueError):
        parse_duration(text)
