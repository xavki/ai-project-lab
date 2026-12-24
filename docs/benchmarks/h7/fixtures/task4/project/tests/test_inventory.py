import pytest

from inventory import Inventory, OutOfStock


def make():
    return Inventory({"apple": 5, "pear": 1})


def test_reserve_reduces_available_units():
    inv = make()
    first = inv.reserve("apple", 2)
    second = inv.reserve("apple", 3)
    assert first != second and inv.available["apple"] == 0


def test_reserve_more_than_available_changes_nothing():
    inv = make()
    with pytest.raises(OutOfStock):
        inv.reserve("pear", 2)
    assert inv.available["pear"] == 1 and inv.reservations == {}


@pytest.mark.parametrize("quantity", [0, -1, 1.5])
def test_invalid_quantity(quantity):
    with pytest.raises(ValueError):
        make().reserve("apple", quantity)


def test_unknown_sku():
    with pytest.raises(KeyError):
        make().reserve("kiwi", 1)


def test_release_makes_units_available_again():
    inv = make()
    rid = inv.reserve("apple", 4)
    inv.release(rid)
    assert inv.available["apple"] == 5 and rid not in inv.reservations


def test_release_twice_or_unknown():
    inv = make()
    rid = inv.reserve("pear", 1)
    inv.release(rid)
    with pytest.raises(KeyError):
        inv.release(rid)
    with pytest.raises(KeyError):
        inv.release(999)
