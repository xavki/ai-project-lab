"""Customer cohorts."""

from dataclasses import dataclass, field


@dataclass
class Cohort:
    month: object = None
    customers: object = None
    retained: object = None
    orders: object = None
    churn: object = None
    tags: list = field(default_factory=list)


class CohortStore:
    """In-memory store of cohorts, keyed by month."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Cohort) -> None:
        if item.month in self._items:
            raise ValueError(f"duplicate month: {item.month}")
        self._items[item.month] = item

    def get(self, month) -> Cohort:
        return self._items[month]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Cohort]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Cohort:
    """Build a cohort from a CSV/ERP row (missing columns become None)."""
    return Cohort(month=row.get("month"), customers=row.get("customers"), retained=row.get("retained"), orders=row.get("orders"), churn=row.get("churn"))


def to_row(item: Cohort) -> dict:
    return {"month": item.month, "customers": item.customers, "retained": item.retained, "orders": item.orders, "churn": item.churn}


def validate(item: Cohort) -> list[str]:
    problems = []
    if item.month in (None, ""):
        problems.append("month is required")
    if item.customers is None:
        problems.append("customers is missing")
    if item.retained is None:
        problems.append("retained is missing")
    return problems


def summary(items: list[Cohort]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_customers": sum(1 for i in items if i.customers is None)}
