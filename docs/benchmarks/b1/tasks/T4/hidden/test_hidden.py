from decimal import Decimal

import pytest

import shipping
from shipping import shipping_cost

EXISTING = [
    (0.5, 'ES', False, False, '4.50'),
    (0.5, 'ES', False, True, '4.05'),
    (0.5, 'ES', True, False, '6.75'),
    (0.5, 'ES', True, True, '6.08'),
    (2, 'ES', False, False, '4.50'),
    (2, 'ES', False, True, '4.05'),
    (2, 'ES', True, False, '6.75'),
    (2, 'ES', True, True, '6.08'),
    (2.01, 'ES', False, False, '7.90'),
    (2.01, 'ES', False, True, '7.11'),
    (2.01, 'ES', True, False, '11.85'),
    (2.01, 'ES', True, True, '10.67'),
    (10, 'ES', False, False, '7.90'),
    (10, 'ES', False, True, '7.11'),
    (10, 'ES', True, False, '11.85'),
    (10, 'ES', True, True, '10.67'),
    (10.01, 'ES', False, False, '12.50'),
    (10.01, 'ES', False, True, '11.25'),
    (10.01, 'ES', True, False, '18.75'),
    (10.01, 'ES', True, True, '16.88'),
    (30, 'ES', False, False, '12.50'),
    (30, 'ES', False, True, '11.25'),
    (30, 'ES', True, False, '18.75'),
    (30, 'ES', True, True, '16.88'),
    (0.5, 'FR', False, False, '6.00'),
    (0.5, 'FR', False, True, '5.40'),
    (0.5, 'FR', True, False, '9.00'),
    (0.5, 'FR', True, True, '8.10'),
    (2, 'FR', False, False, '6.00'),
    (2, 'FR', False, True, '5.40'),
    (2, 'FR', True, False, '9.00'),
    (2, 'FR', True, True, '8.10'),
    (2.01, 'FR', False, False, '9.50'),
    (2.01, 'FR', False, True, '8.55'),
    (2.01, 'FR', True, False, '14.25'),
    (2.01, 'FR', True, True, '12.83'),
    (10, 'FR', False, False, '9.50'),
    (10, 'FR', False, True, '8.55'),
    (10, 'FR', True, False, '14.25'),
    (10, 'FR', True, True, '12.83'),
    (10.01, 'FR', False, False, '15.00'),
    (10.01, 'FR', False, True, '13.50'),
    (10.01, 'FR', True, False, '22.50'),
    (10.01, 'FR', True, True, '20.25'),
    (30, 'FR', False, False, '15.00'),
    (30, 'FR', False, True, '13.50'),
    (30, 'FR', True, False, '22.50'),
    (30, 'FR', True, True, '20.25'),
    (0.5, 'DE', False, False, '6.50'),
    (0.5, 'DE', False, True, '5.85'),
    (0.5, 'DE', True, False, '9.75'),
    (0.5, 'DE', True, True, '8.78'),
    (2, 'DE', False, False, '6.50'),
    (2, 'DE', False, True, '5.85'),
    (2, 'DE', True, False, '9.75'),
    (2, 'DE', True, True, '8.78'),
    (2.01, 'DE', False, False, '10.00'),
    (2.01, 'DE', False, True, '9.00'),
    (2.01, 'DE', True, False, '15.00'),
    (2.01, 'DE', True, True, '13.50'),
    (10, 'DE', False, False, '10.00'),
    (10, 'DE', False, True, '9.00'),
    (10, 'DE', True, False, '15.00'),
    (10, 'DE', True, True, '13.50'),
    (10.01, 'DE', False, False, '16.00'),
    (10.01, 'DE', False, True, '14.40'),
    (10.01, 'DE', True, False, '24.00'),
    (10.01, 'DE', True, True, '21.60'),
    (30, 'DE', False, False, '16.00'),
    (30, 'DE', False, True, '14.40'),
    (30, 'DE', True, False, '24.00'),
    (30, 'DE', True, True, '21.60'),
    (0.5, 'US', False, False, '15.00'),
    (0.5, 'US', False, True, '13.50'),
    (2, 'US', False, False, '15.00'),
    (2, 'US', False, True, '13.50'),
    (2.01, 'US', False, False, '25.00'),
    (2.01, 'US', False, True, '22.50'),
    (10, 'US', False, False, '25.00'),
    (10, 'US', False, True, '22.50'),
    (10.01, 'US', False, False, '40.00'),
    (10.01, 'US', False, True, '36.00'),
    (30, 'US', False, False, '40.00'),
    (30, 'US', False, True, '36.00'),
]


@pytest.mark.parametrize(("weight", "country", "express", "member", "expected"), EXISTING)
def test_R1_existing_countries_unchanged(weight, country, express, member, expected):
    assert shipping_cost(weight, country, express=express, member=member) == Decimal(expected)


@pytest.mark.parametrize(("weight", "express", "member", "expected"), [
    (0.5, False, False, "5.00"), (2, False, False, "5.00"), (2.01, False, False, "8.50"), (10, False, False, "8.50"),
    (10.01, False, False, "13.00"), (30, False, False, "13.00"), (2, True, False, "7.50"), (2, False, True, "4.50"),
    (30, True, True, "17.55")])
def test_R2_portugal(weight, express, member, expected):
    assert shipping_cost(weight, "PT", express=express, member=member) == Decimal(expected)


@pytest.mark.parametrize("weight", [0, -1, 30.01, 100])
def test_R3_invalid_weight(weight):
    with pytest.raises(ValueError):
        shipping_cost(weight, "ES")


def test_R3_unknown_country_message():
    with pytest.raises(ValueError, match="XX"):
        shipping_cost(1, "XX")


def test_R3_no_express_to_us():
    with pytest.raises(ValueError):
        shipping_cost(1, "US", express=True)


def test_R4_decimal_two_places():
    result = shipping_cost(1, "DE", express=True, member=True)
    assert isinstance(result, Decimal) and result == Decimal("8.78") and result.as_tuple().exponent == -2


def test_R5_new_country_by_data(monkeypatch):
    monkeypatch.setitem(shipping.RATES, "IT", (Decimal("5.50"), Decimal("9.00"), Decimal("14.00")))
    assert shipping_cost(1, "IT") == Decimal("5.50")
    assert shipping_cost(5, "IT", express=True) == Decimal("13.50")
    assert set(shipping.RATES) >= {"ES", "FR", "DE", "US", "PT"}
