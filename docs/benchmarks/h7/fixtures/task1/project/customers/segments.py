"""Customer segments."""

from dataclasses import dataclass, field


@dataclass
class Segment:
    code: object = None
    name: object = None
    discount_pct: object = None
    min_orders: object = None
    priority: object = None
    tags: list = field(default_factory=list)


class SegmentStore:
    """In-memory store of segments, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Segment) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Segment:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Segment]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Segment:
    """Build a segment from a CSV/ERP row (missing columns become None)."""
    return Segment(code=row.get("code"), name=row.get("name"), discount_pct=row.get("discount_pct"), min_orders=row.get("min_orders"), priority=row.get("priority"))


def to_row(item: Segment) -> dict:
    return {"code": item.code, "name": item.name, "discount_pct": item.discount_pct, "min_orders": item.min_orders, "priority": item.priority}


def validate(item: Segment) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.name is None:
        problems.append("name is missing")
    if item.discount_pct is None:
        problems.append("discount_pct is missing")
    return problems


def summary(items: list[Segment]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_name": sum(1 for i in items if i.name is None)}
