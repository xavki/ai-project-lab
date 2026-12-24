from t6_mod import calculate_price
def test_calc():
    res = calculate_price(100, 21, 0)
    assert res == 90.0
