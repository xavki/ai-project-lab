"""Shipping zones."""

from dataclasses import dataclass, field


@dataclass
class Zone:
    code: object = None
    countries: object = None
    base_days: object = None
    surcharge: object = None
    active: object = None
    tags: list = field(default_factory=list)


class ZoneStore:
    """In-memory store of zones, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Zone) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Zone:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Zone]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Zone:
    """Build a zone from a CSV/ERP row (missing columns become None)."""
    return Zone(code=row.get("code"), countries=row.get("countries"), base_days=row.get("base_days"), surcharge=row.get("surcharge"), active=row.get("active"))


def to_row(item: Zone) -> dict:
    return {"code": item.code, "countries": item.countries, "base_days": item.base_days, "surcharge": item.surcharge, "active": item.active}


def validate(item: Zone) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.countries is None:
        problems.append("countries is missing")
    if item.base_days is None:
        problems.append("base_days is missing")
    return problems


def summary(items: list[Zone]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_countries": sum(1 for i in items if i.countries is None)}
