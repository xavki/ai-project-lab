from t2_mod import InventoryStore
def test_basic_allocate():
    inv = InventoryStore({'item1': 10})
    assert inv.allocate_order({'item1': 2}) is True
