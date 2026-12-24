"""Monthly sales report: net sales per customer for current orders."""

from collections import defaultdict
from decimal import Decimal

from orders.repository import orders_for_month
from pricing.totals import order_total


def sales_by_customer(year: int, month: int, orders=None) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for order in orders if orders is not None else orders_for_month(year, month):
        totals[order["customer"]] += order_total(order["lines"])
    return dict(totals)


def render(year: int, month: int, orders=None) -> str:
    rows = [f"Monthly sales {year}-{month:02d}"]
    data = sales_by_customer(year, month, orders)
    for customer in sorted(data):
        rows.append(f"{customer:<20}{data[customer]:>12}")
    rows.append(f"{'TOTAL':<20}{sum(data.values(), Decimal('0.00')):>12}")
    return "\n".join(rows)
