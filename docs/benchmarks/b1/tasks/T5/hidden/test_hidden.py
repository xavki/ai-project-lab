import pytest

from bank import Bank, InsufficientFunds


@pytest.fixture
def bank():
    b = Bank()
    b.open("ana", 1000)
    b.open("bob", 50)
    return b


def test_R1_moves_money(bank):
    bank.transfer("ana", "bob", 1000)
    assert bank.balances == {"ana": 0, "bob": 1050}


@pytest.mark.parametrize("amount", [0, -5, 1.5, 10.0, True, "10", None])
def test_R2_invalid_amounts(bank, amount):
    with pytest.raises(ValueError):
        bank.transfer("ana", "bob", amount)


def test_R3_insufficient_funds_changes_nothing(bank):
    with pytest.raises(InsufficientFunds):
        bank.transfer("bob", "ana", 51)
    assert bank.balances == {"ana": 1000, "bob": 50}


@pytest.mark.parametrize(("src", "dst"), [("zoe", "ana"), ("ana", "zoe")])
def test_R4_unknown_account(bank, src, dst):
    with pytest.raises(KeyError):
        bank.transfer(src, dst, 10)
    assert bank.balances == {"ana": 1000, "bob": 50}


def test_R5_same_account(bank):
    with pytest.raises(ValueError):
        bank.transfer("ana", "ana", 10)


def test_R6_history_only_successful(bank):
    bank.transfer("ana", "bob", 100)
    for src, dst, amount in (("bob", "ana", 10_000), ("ana", "bob", 0)):  # failures (their type is R2/R3)
        with pytest.raises(Exception):  # noqa: B017
            bank.transfer(src, dst, amount)
    bank.transfer("bob", "ana", 20)
    assert bank.history == [("ana", "bob", 100), ("bob", "ana", 20)]


def test_R7_total_is_conserved(bank):
    attempts = [("ana", "bob", 300), ("bob", "ana", 5000), ("ana", "zoe", 1), ("bob", "ana", 350), ("ana", "ana", 1)]
    for src, dst, amount in attempts:
        try:
            bank.transfer(src, dst, amount)
        except (ValueError, KeyError, InsufficientFunds):
            pass
        assert sum(bank.balances.values()) == 1050
