"""Operational KPIs."""

from dataclasses import dataclass, field


@dataclass
class Kpi:
    name: object = None
    value: object = None
    target: object = None
    period: object = None
    trend: object = None
    tags: list = field(default_factory=list)


class KpiStore:
    """In-memory store of kpis, keyed by name."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Kpi) -> None:
        if item.name in self._items:
            raise ValueError(f"duplicate name: {item.name}")
        self._items[item.name] = item

    def get(self, name) -> Kpi:
        return self._items[name]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Kpi]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Kpi:
    """Build a kpi from a CSV/ERP row (missing columns become None)."""
    return Kpi(name=row.get("name"), value=row.get("value"), target=row.get("target"), period=row.get("period"), trend=row.get("trend"))


def to_row(item: Kpi) -> dict:
    return {"name": item.name, "value": item.value, "target": item.target, "period": item.period, "trend": item.trend}


def validate(item: Kpi) -> list[str]:
    problems = []
    if item.name in (None, ""):
        problems.append("name is required")
    if item.value is None:
        problems.append("value is missing")
    if item.target is None:
        problems.append("target is missing")
    return problems


def summary(items: list[Kpi]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_value": sum(1 for i in items if i.value is None)}
