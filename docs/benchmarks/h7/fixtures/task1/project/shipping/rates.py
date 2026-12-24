"""Shipping rates by weight band (euros)."""

from decimal import Decimal

BANDS = [(1000, Decimal("3.90")), (5000, Decimal("6.50")), (20000, Decimal("12.00"))]


def shipping_cost(weight_grams: int, free_from: Decimal | None = None, subtotal: Decimal = Decimal(0)) -> Decimal:
    if free_from is not None and subtotal >= free_from:
        return Decimal("0.00")
    for limit, price in BANDS:
        if weight_grams <= limit:
            return price
    raise ValueError("parcel too heavy")
