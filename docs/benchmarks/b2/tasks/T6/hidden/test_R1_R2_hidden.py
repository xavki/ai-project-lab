from t6_mod import calculate_price
def test_R1_R2_timezone_discount():
    # 18:00 UTC + 3 hours offset = 21:00 local time -> discount applies
    res = calculate_price(100.0, 18, 3)
    assert res == 90.0
