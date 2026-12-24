"""Export of booked amounts to the accounting system (amounts already computed by pricing)."""

from dataclasses import dataclass, field


@dataclass
class Booking:
    account: object = None
    debit: object = None
    credit: object = None
    date: object = None
    ref: object = None
    tags: list = field(default_factory=list)


class BookingStore:
    """In-memory store of bookings, keyed by account."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Booking) -> None:
        if item.account in self._items:
            raise ValueError(f"duplicate account: {item.account}")
        self._items[item.account] = item

    def get(self, account) -> Booking:
        return self._items[account]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Booking]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Booking:
    """Build a booking from a CSV/ERP row (missing columns become None)."""
    return Booking(account=row.get("account"), debit=row.get("debit"), credit=row.get("credit"), date=row.get("date"), ref=row.get("ref"))


def to_row(item: Booking) -> dict:
    return {"account": item.account, "debit": item.debit, "credit": item.credit, "date": item.date, "ref": item.ref}


def validate(item: Booking) -> list[str]:
    problems = []
    if item.account in (None, ""):
        problems.append("account is required")
    if item.debit is None:
        problems.append("debit is missing")
    if item.credit is None:
        problems.append("credit is missing")
    return problems


def summary(items: list[Booking]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_debit": sum(1 for i in items if i.debit is None)}
