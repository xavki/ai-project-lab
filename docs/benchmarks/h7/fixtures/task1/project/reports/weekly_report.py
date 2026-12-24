"""Weekly operations report (orders and parcels, no amounts)."""

from dataclasses import dataclass, field


@dataclass
class WeeklyRow:
    week: object = None
    orders: object = None
    parcels: object = None
    returns: object = None
    late: object = None
    tags: list = field(default_factory=list)


class WeeklyRowStore:
    """In-memory store of weekly rows, keyed by week."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: WeeklyRow) -> None:
        if item.week in self._items:
            raise ValueError(f"duplicate week: {item.week}")
        self._items[item.week] = item

    def get(self, week) -> WeeklyRow:
        return self._items[week]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[WeeklyRow]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> WeeklyRow:
    """Build a weekly row from a CSV/ERP row (missing columns become None)."""
    return WeeklyRow(week=row.get("week"), orders=row.get("orders"), parcels=row.get("parcels"), returns=row.get("returns"), late=row.get("late"))


def to_row(item: WeeklyRow) -> dict:
    return {"week": item.week, "orders": item.orders, "parcels": item.parcels, "returns": item.returns, "late": item.late}


def validate(item: WeeklyRow) -> list[str]:
    problems = []
    if item.week in (None, ""):
        problems.append("week is required")
    if item.orders is None:
        problems.append("orders is missing")
    if item.parcels is None:
        problems.append("parcels is missing")
    return problems


def summary(items: list[WeeklyRow]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_orders": sum(1 for i in items if i.orders is None)}
