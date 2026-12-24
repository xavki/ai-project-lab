from bank import Bank


def test_R1_simple_transfer():
    bank = Bank()
    bank.open("ana", 1000)
    bank.open("bob", 0)
    bank.transfer("ana", "bob", 300)
    assert bank.balances == {"ana": 700, "bob": 300}
