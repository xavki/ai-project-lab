from decimal import Decimal

def calculate_price(amount, utc_hour, offset_hours):
    # BUG: uses float and ignores offset_hours
    price = float(amount)
    if 20 <= utc_hour <= 23:
        price *= 0.9
    return round(price, 2)
