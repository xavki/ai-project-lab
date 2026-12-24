from t2_mod import InventoryStore
def test_R1_R2_rollback():
    inv = InventoryStore({'item1': 5, 'item2': 1})
    res = inv.allocate_order({'item1': 3, 'item2': 10})
    assert res is False
    assert inv.stock['item1'] == 5
