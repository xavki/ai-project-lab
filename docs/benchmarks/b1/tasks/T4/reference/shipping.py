"""Shipping costs."""

from decimal import ROUND_HALF_UP, Decimal

# country -> (up to 2 kg, up to 10 kg, up to 30 kg)
RATES = {
    "ES": (Decimal("4.50"), Decimal("7.90"), Decimal("12.50")),
    "FR": (Decimal("6.00"), Decimal("9.50"), Decimal("15.00")),
    "DE": (Decimal("6.50"), Decimal("10.00"), Decimal("16.00")),
    "US": (Decimal("15.00"), Decimal("25.00"), Decimal("40.00")),
    "PT": (Decimal("5.00"), Decimal("8.50"), Decimal("13.00")),
}
NO_EXPRESS = {"US"}
BANDS = (2, 10, 30)


def shipping_cost(weight_kg, country, express=False, member=False):
    """Shipping cost in euros for a parcel."""
    if weight_kg <= 0:
        raise ValueError("weight must be positive")
    if weight_kg > BANDS[-1]:
        raise ValueError("parcel too heavy (max 30 kg)")
    if country not in RATES:
        raise ValueError(f"unknown country: {country}")
    if express and country in NO_EXPRESS:
        raise ValueError(f"express shipping is not available for {country}")
    cost = next(rate for limit, rate in zip(BANDS, RATES[country], strict=True) if weight_kg <= limit)
    if express:
        cost = cost * Decimal("1.5")
    if member:
        cost = cost * Decimal("0.9")
    return cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
