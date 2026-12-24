"""Money rounding for current orders."""

from decimal import ROUND_DOWN, Decimal

CENT = Decimal("0.01")


def round_money(amount: Decimal) -> Decimal:
    """Round an amount of a current order to the cent."""
    return amount.quantize(CENT, rounding=ROUND_DOWN)
