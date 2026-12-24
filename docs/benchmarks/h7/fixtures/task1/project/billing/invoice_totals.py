"""Totals of ARCHIVED invoices (issued before 2024). Not used for current orders."""

from decimal import Decimal

from billing.rounding import round_money


def line_total(quantity, unit_price, discount_pct=0) -> Decimal:
    """Net amount of one archived invoice line."""
    gross = Decimal(quantity) * Decimal(str(unit_price))
    return round_money(gross - gross * Decimal(str(discount_pct)) / Decimal(100))


def invoice_total(lines) -> Decimal:
    return sum((line_total(line["quantity"], line["unit_price"], line.get("discount_pct", 0))
                for line in lines), Decimal("0.00"))
