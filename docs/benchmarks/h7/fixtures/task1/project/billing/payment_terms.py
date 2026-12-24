"""Payment terms."""

from dataclasses import dataclass, field


@dataclass
class PaymentTerm:
    code: object = None
    days: object = None
    early_discount_pct: object = None
    late_fee_pct: object = None
    active: object = None
    tags: list = field(default_factory=list)


class PaymentTermStore:
    """In-memory store of payment terms, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: PaymentTerm) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> PaymentTerm:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[PaymentTerm]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> PaymentTerm:
    """Build a payment term from a CSV/ERP row (missing columns become None)."""
    return PaymentTerm(code=row.get("code"), days=row.get("days"), early_discount_pct=row.get("early_discount_pct"), late_fee_pct=row.get("late_fee_pct"), active=row.get("active"))


def to_row(item: PaymentTerm) -> dict:
    return {"code": item.code, "days": item.days, "early_discount_pct": item.early_discount_pct, "late_fee_pct": item.late_fee_pct, "active": item.active}


def validate(item: PaymentTerm) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.days is None:
        problems.append("days is missing")
    if item.early_discount_pct is None:
        problems.append("early_discount_pct is missing")
    return problems


def summary(items: list[PaymentTerm]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_days": sum(1 for i in items if i.days is None)}
