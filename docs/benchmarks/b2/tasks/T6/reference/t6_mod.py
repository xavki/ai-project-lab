from decimal import Decimal, ROUND_HALF_UP

def calculate_price(amount, utc_hour, offset_hours):
    dec_amt = Decimal(str(amount))
    local_hour = (utc_hour + offset_hours) % 24
    if 20 <= local_hour <= 23:
        dec_amt *= Decimal('0.90')
    return float(dec_amt.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
