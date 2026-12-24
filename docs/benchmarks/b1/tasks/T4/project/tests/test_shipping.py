from decimal import Decimal

from shipping import shipping_cost


def test_R1_spain_small_parcel():
    assert shipping_cost(1, "ES") == Decimal("4.50")


def test_R2_portugal_small_parcel():
    assert shipping_cost(1, "PT") == Decimal("5.00")
