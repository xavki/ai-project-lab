"""Loyalty points."""

from dataclasses import dataclass, field


@dataclass
class LoyaltyEntry:
    customer: object = None
    points: object = None
    reason: object = None
    expires: object = None
    order_id: object = None
    tags: list = field(default_factory=list)


class LoyaltyEntryStore:
    """In-memory store of loyalty entrys, keyed by customer."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: LoyaltyEntry) -> None:
        if item.customer in self._items:
            raise ValueError(f"duplicate customer: {item.customer}")
        self._items[item.customer] = item

    def get(self, customer) -> LoyaltyEntry:
        return self._items[customer]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[LoyaltyEntry]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> LoyaltyEntry:
    """Build a loyalty entry from a CSV/ERP row (missing columns become None)."""
    return LoyaltyEntry(customer=row.get("customer"), points=row.get("points"), reason=row.get("reason"), expires=row.get("expires"), order_id=row.get("order_id"))


def to_row(item: LoyaltyEntry) -> dict:
    return {"customer": item.customer, "points": item.points, "reason": item.reason, "expires": item.expires, "order_id": item.order_id}


def validate(item: LoyaltyEntry) -> list[str]:
    problems = []
    if item.customer in (None, ""):
        problems.append("customer is required")
    if item.points is None:
        problems.append("points is missing")
    if item.reason is None:
        problems.append("reason is missing")
    return problems


def summary(items: list[LoyaltyEntry]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_points": sum(1 for i in items if i.points is None)}
