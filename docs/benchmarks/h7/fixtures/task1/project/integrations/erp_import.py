"""Import of the ERP order export."""

from dataclasses import dataclass, field


@dataclass
class ErpRecord:
    order_id: object = None
    customer: object = None
    date: object = None
    sku: object = None
    quantity: object = None
    tags: list = field(default_factory=list)


class ErpRecordStore:
    """In-memory store of erp records, keyed by order_id."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: ErpRecord) -> None:
        if item.order_id in self._items:
            raise ValueError(f"duplicate order_id: {item.order_id}")
        self._items[item.order_id] = item

    def get(self, order_id) -> ErpRecord:
        return self._items[order_id]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[ErpRecord]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> ErpRecord:
    """Build a erp record from a CSV/ERP row (missing columns become None)."""
    return ErpRecord(order_id=row.get("order_id"), customer=row.get("customer"), date=row.get("date"), sku=row.get("sku"), quantity=row.get("quantity"))


def to_row(item: ErpRecord) -> dict:
    return {"order_id": item.order_id, "customer": item.customer, "date": item.date, "sku": item.sku, "quantity": item.quantity}


def validate(item: ErpRecord) -> list[str]:
    problems = []
    if item.order_id in (None, ""):
        problems.append("order_id is required")
    if item.customer is None:
        problems.append("customer is missing")
    if item.date is None:
        problems.append("date is missing")
    return problems


def summary(items: list[ErpRecord]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_customer": sum(1 for i in items if i.customer is None)}
