"""Stock transfers."""

from dataclasses import dataclass, field


@dataclass
class Transfer:
    sku: object = None
    source: object = None
    target: object = None
    quantity: object = None
    status: object = None
    tags: list = field(default_factory=list)


class TransferStore:
    """In-memory store of transfers, keyed by sku."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Transfer) -> None:
        if item.sku in self._items:
            raise ValueError(f"duplicate sku: {item.sku}")
        self._items[item.sku] = item

    def get(self, sku) -> Transfer:
        return self._items[sku]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Transfer]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Transfer:
    """Build a transfer from a CSV/ERP row (missing columns become None)."""
    return Transfer(sku=row.get("sku"), source=row.get("source"), target=row.get("target"), quantity=row.get("quantity"), status=row.get("status"))


def to_row(item: Transfer) -> dict:
    return {"sku": item.sku, "source": item.source, "target": item.target, "quantity": item.quantity, "status": item.status}


def validate(item: Transfer) -> list[str]:
    problems = []
    if item.sku in (None, ""):
        problems.append("sku is required")
    if item.source is None:
        problems.append("source is missing")
    if item.target is None:
        problems.append("target is missing")
    return problems


def summary(items: list[Transfer]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_source": sum(1 for i in items if i.source is None)}
