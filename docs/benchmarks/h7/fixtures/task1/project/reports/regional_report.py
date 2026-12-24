"""Orders per region (counts only)."""

from dataclasses import dataclass, field


@dataclass
class RegionRow:
    region: object = None
    orders: object = None
    customers: object = None
    returns: object = None
    share: object = None
    tags: list = field(default_factory=list)


class RegionRowStore:
    """In-memory store of region rows, keyed by region."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: RegionRow) -> None:
        if item.region in self._items:
            raise ValueError(f"duplicate region: {item.region}")
        self._items[item.region] = item

    def get(self, region) -> RegionRow:
        return self._items[region]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[RegionRow]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> RegionRow:
    """Build a region row from a CSV/ERP row (missing columns become None)."""
    return RegionRow(region=row.get("region"), orders=row.get("orders"), customers=row.get("customers"), returns=row.get("returns"), share=row.get("share"))


def to_row(item: RegionRow) -> dict:
    return {"region": item.region, "orders": item.orders, "customers": item.customers, "returns": item.returns, "share": item.share}


def validate(item: RegionRow) -> list[str]:
    problems = []
    if item.region in (None, ""):
        problems.append("region is required")
    if item.orders is None:
        problems.append("orders is missing")
    if item.customers is None:
        problems.append("customers is missing")
    return problems


def summary(items: list[RegionRow]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_orders": sum(1 for i in items if i.orders is None)}
