from pricing import PricingEngine


def test_vip_pre_tax_discount_order() -> None:
    engine = PricingEngine()
    # item_cost = 100, base discount = 0, tier="vip" => 10% vip discount on net cost => net = 90
    # tax = 90 * 0.10 = 9 => total = 99.0
    result = engine.calculate_price(100.0, 0.10, discount=0.0, tier="vip")
    assert result["net"] == 90.0, f"Expected net=90.0, got {result['net']}"
    assert result["tax"] == 9.0, f"Expected tax=9.0, got {result['tax']}"
    assert result["total"] == 99.0, f"Expected total=99.0, got {result['total']}"
    assert result["discount_applied"] == 10.0


def test_vip_with_explicit_discount() -> None:
    engine = PricingEngine()
    # item_cost = 200, discount = 20 => cost after base discount = 180
    # VIP 10% additional discount on net => 180 * 0.90 = 162 net
    # tax (10%) = 16.2 => total = 178.2
    result = engine.calculate_price(200.0, 0.10, discount=20.0, tier="vip")
    assert result["net"] == 162.0
    assert result["tax"] == 16.20
    assert result["total"] == 178.20
    assert result["discount_applied"] == 38.0  # 20 base + 18 vip
