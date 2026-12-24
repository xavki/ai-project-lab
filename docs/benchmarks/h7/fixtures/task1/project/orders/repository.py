"""In-memory order store (the real service reads them from the ERP export)."""

ORDERS = [
    {"id": 1, "customer": "acme", "date": "2025-03-02",
     "lines": [{"sku": "PEN-01", "quantity": 3, "unit_price": "12.35", "discount_pct": 10}]},
    {"id": 2, "customer": "globex", "date": "2025-03-05",
     "lines": [{"sku": "CLIP-9", "quantity": 1, "unit_price": "0.99", "discount_pct": 50},
               {"sku": "PAD-A4", "quantity": 2, "unit_price": "10.00", "discount_pct": 25}]},
    {"id": 3, "customer": "acme", "date": "2025-04-01",
     "lines": [{"sku": "INK-B", "quantity": 1, "unit_price": "5.00"}]},
]


def orders_for_month(year: int, month: int):
    prefix = f"{year}-{month:02d}-"
    return [o for o in ORDERS if o["date"].startswith(prefix)]
