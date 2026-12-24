"""Shipping costs."""

from decimal import ROUND_HALF_UP, Decimal

RATES = {
    "ES": (Decimal("4.50"), Decimal("7.90"), Decimal("12.50")),
    "FR": (Decimal("6.00"), Decimal("9.50"), Decimal("15.00")),
    "DE": (Decimal("6.50"), Decimal("10.00"), Decimal("16.00")),
    "US": (Decimal("15.00"), Decimal("25.00"), Decimal("40.00")),
    "PT": (Decimal("5.00"), Decimal("8.50"), Decimal("13.00")),
}


def shipping_cost(weight_kg, country, express=False, member=False):
    """Shipping cost in euros for a parcel."""
    if weight_kg <= 0 or weight_kg > 30:
        raise ValueError("invalid weight")
    if country not in RATES:
        raise ValueError(f"unknown country: {country}")
    if express and country == "US":
        raise ValueError("no express to US")
    small, medium, large = RATES[country]
    cost = small if weight_kg < 2 else medium if weight_kg < 10 else large
    if express:
        cost = cost * Decimal("1.5")
    if member:
        cost = cost * Decimal("0.9")
    return cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
