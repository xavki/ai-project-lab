"""Discount rules for current orders."""

from decimal import Decimal


def discount_factor(discount_pct) -> Decimal:
    """Multiplier for a percentage discount between 0 and 100."""
    pct = Decimal(str(discount_pct))
    if pct < 0 or pct > 100:
        raise ValueError(f"invalid discount: {discount_pct}")
    return (Decimal(100) - pct) / Decimal(100)


def best_discount(*candidates) -> Decimal:
    """Customers get the single best applicable discount, never the sum."""
    values = [Decimal(str(c)) for c in candidates if c is not None]
    return max(values, default=Decimal(0))
