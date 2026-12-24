"""Warehouses."""

from dataclasses import dataclass, field


@dataclass
class Warehouse:
    code: object = None
    name: object = None
    country: object = None
    capacity: object = None
    active: object = None
    tags: list = field(default_factory=list)


class WarehouseStore:
    """In-memory store of warehouses, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Warehouse) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Warehouse:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Warehouse]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Warehouse:
    """Build a warehouse from a CSV/ERP row (missing columns become None)."""
    return Warehouse(code=row.get("code"), name=row.get("name"), country=row.get("country"), capacity=row.get("capacity"), active=row.get("active"))


def to_row(item: Warehouse) -> dict:
    return {"code": item.code, "name": item.name, "country": item.country, "capacity": item.capacity, "active": item.active}


def validate(item: Warehouse) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.name is None:
        problems.append("name is missing")
    if item.country is None:
        problems.append("country is missing")
    return problems


def summary(items: list[Warehouse]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_name": sum(1 for i in items if i.name is None)}
