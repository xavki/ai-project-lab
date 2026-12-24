"""Shipping costs."""

from decimal import ROUND_HALF_UP, Decimal


def shipping_cost(weight_kg, country, express=False, member=False):
    """Shipping cost in euros for a parcel."""
    if weight_kg <= 0:
        raise ValueError("weight must be positive")
    if weight_kg > 30:
        raise ValueError("parcel too heavy (max 30 kg)")
    if country == "ES":
        if weight_kg <= 2:
            base = Decimal("4.50")
        elif weight_kg <= 10:
            base = Decimal("7.90")
        else:
            base = Decimal("12.50")
    elif country == "FR":
        if weight_kg <= 2:
            base = Decimal("6.00")
        elif weight_kg <= 10:
            base = Decimal("9.50")
        else:
            base = Decimal("15.00")
    elif country == "DE":
        if weight_kg <= 2:
            base = Decimal("6.50")
        elif weight_kg <= 10:
            base = Decimal("10.00")
        else:
            base = Decimal("16.00")
    elif country == "US":
        if express:
            raise ValueError("express shipping is not available for US")
        if weight_kg <= 2:
            base = Decimal("15.00")
        elif weight_kg <= 10:
            base = Decimal("25.00")
        else:
            base = Decimal("40.00")
    else:
        raise ValueError(f"unknown country: {country}")
    cost = base
    if express:
        cost = cost * Decimal("1.5")
    if member:
        cost = cost * Decimal("0.9")
    return cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
