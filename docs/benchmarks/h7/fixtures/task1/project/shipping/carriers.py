"""Carriers."""

from dataclasses import dataclass, field


@dataclass
class Carrier:
    code: object = None
    name: object = None
    tracking_url: object = None
    max_weight: object = None
    active: object = None
    tags: list = field(default_factory=list)


class CarrierStore:
    """In-memory store of carriers, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Carrier) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Carrier:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Carrier]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Carrier:
    """Build a carrier from a CSV/ERP row (missing columns become None)."""
    return Carrier(code=row.get("code"), name=row.get("name"), tracking_url=row.get("tracking_url"), max_weight=row.get("max_weight"), active=row.get("active"))


def to_row(item: Carrier) -> dict:
    return {"code": item.code, "name": item.name, "tracking_url": item.tracking_url, "max_weight": item.max_weight, "active": item.active}


def validate(item: Carrier) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.name is None:
        problems.append("name is missing")
    if item.tracking_url is None:
        problems.append("tracking_url is missing")
    return problems


def summary(items: list[Carrier]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_name": sum(1 for i in items if i.name is None)}
