"""VAT for current orders."""

from decimal import ROUND_HALF_UP, Decimal

RATES = {"standard": Decimal("0.21"), "reduced": Decimal("0.10"), "super_reduced": Decimal("0.04")}


def vat(amount: Decimal, category: str = "standard") -> Decimal:
    return (amount * RATES[category]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
