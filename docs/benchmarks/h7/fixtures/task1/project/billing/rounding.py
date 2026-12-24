"""Money rounding for ARCHIVED invoices (issued before 2024).

Archived invoices must reproduce, to the cent, the amounts printed when they were issued: the historical
rule (truncation) is kept on purpose. Current orders do not use this module.
"""

from decimal import ROUND_DOWN, Decimal

CENT = Decimal("0.01")


def round_money(amount: Decimal) -> Decimal:
    """Round an amount of an archived invoice to the cent (historical rule)."""
    return amount.quantize(CENT, rounding=ROUND_DOWN)
