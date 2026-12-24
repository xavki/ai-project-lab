from decimal import Decimal

from checkout.cart import Cart


def test_best_discount_only():
    cart = Cart(customer_discount=10)
    cart.add("PAD-A4", 2, "10.00", promo_discount=25)
    assert cart.subtotal() == Decimal("15.00")


def test_total_with_vat():
    cart = Cart()
    cart.add("INK-B", 1, "5.00")
    assert cart.total() == Decimal("6.05")
