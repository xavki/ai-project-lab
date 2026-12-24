"""Stock report."""

from dataclasses import dataclass, field


@dataclass
class StockRow:
    sku: object = None
    warehouse: object = None
    on_hand: object = None
    reserved: object = None
    days_left: object = None
    tags: list = field(default_factory=list)


class StockRowStore:
    """In-memory store of stock rows, keyed by sku."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: StockRow) -> None:
        if item.sku in self._items:
            raise ValueError(f"duplicate sku: {item.sku}")
        self._items[item.sku] = item

    def get(self, sku) -> StockRow:
        return self._items[sku]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[StockRow]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> StockRow:
    """Build a stock row from a CSV/ERP row (missing columns become None)."""
    return StockRow(sku=row.get("sku"), warehouse=row.get("warehouse"), on_hand=row.get("on_hand"), reserved=row.get("reserved"), days_left=row.get("days_left"))


def to_row(item: StockRow) -> dict:
    return {"sku": item.sku, "warehouse": item.warehouse, "on_hand": item.on_hand, "reserved": item.reserved, "days_left": item.days_left}


def validate(item: StockRow) -> list[str]:
    problems = []
    if item.sku in (None, ""):
        problems.append("sku is required")
    if item.warehouse is None:
        problems.append("warehouse is missing")
    if item.on_hand is None:
        problems.append("on_hand is missing")
    return problems


def summary(items: list[StockRow]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_warehouse": sum(1 for i in items if i.warehouse is None)}
