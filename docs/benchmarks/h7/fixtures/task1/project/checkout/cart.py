"""Shopping cart for current orders."""

from decimal import Decimal

from pricing.discounts import best_discount
from pricing.tax import vat
from pricing.totals import line_total


class Cart:
    def __init__(self, customer_discount=None):
        self.lines: list[dict] = []
        self.customer_discount = customer_discount

    def add(self, sku: str, quantity: int, unit_price: str, promo_discount=None) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        discount = best_discount(self.customer_discount, promo_discount)
        self.lines.append({"sku": sku, "quantity": quantity, "unit_price": unit_price, "discount_pct": discount})

    def subtotal(self) -> Decimal:
        return sum((line_total(item["quantity"], item["unit_price"], item["discount_pct"]) for item in self.lines),
                   Decimal("0.00"))

    def total(self) -> Decimal:
        subtotal = self.subtotal()
        return subtotal + vat(subtotal)
