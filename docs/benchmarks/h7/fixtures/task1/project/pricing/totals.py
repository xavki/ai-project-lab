"""Totals of current orders (used by checkout and by the monthly report)."""

from decimal import Decimal

from pricing.discounts import discount_factor
from pricing.rounding import round_money


def line_total(quantity, unit_price, discount_pct=0) -> Decimal:
    """Net amount of one order line, in euros, with two decimals."""
    gross = Decimal(quantity) * Decimal(str(unit_price))
    return round_money(gross * discount_factor(discount_pct))


def order_total(lines) -> Decimal:
    """Sum of the net amounts of all lines of an order."""
    return sum((line_total(line["quantity"], line["unit_price"], line.get("discount_pct", 0))
                for line in lines), Decimal("0.00"))
