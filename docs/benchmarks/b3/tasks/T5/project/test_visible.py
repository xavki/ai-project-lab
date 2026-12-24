from pricing import PricingEngine


def test_standard_pricing() -> None:
    engine = PricingEngine()
    result = engine.calculate_price(100.0, 0.10, discount=10.0, tier="standard")
    assert result["net"] == 90.0
    assert result["tax"] == 9.0
    assert result["total"] == 99.0
    assert result["discount_applied"] == 10.0


def test_vip_discount_is_applied_before_tax() -> None:
    engine = PricingEngine()
    result = engine.calculate_price(50.0, 0.20, tier="vip")
    assert result["net"] == 45.0
    assert result["tax"] == 9.0
    assert result["total"] == 54.0
    assert result["discount_applied"] == 5.0
