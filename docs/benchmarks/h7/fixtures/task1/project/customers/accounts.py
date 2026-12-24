"""Customer accounts."""

from dataclasses import dataclass, field


@dataclass
class Account:
    customer: object = None
    email: object = None
    segment: object = None
    credit_limit: object = None
    active: object = None
    tags: list = field(default_factory=list)


class AccountStore:
    """In-memory store of accounts, keyed by customer."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Account) -> None:
        if item.customer in self._items:
            raise ValueError(f"duplicate customer: {item.customer}")
        self._items[item.customer] = item

    def get(self, customer) -> Account:
        return self._items[customer]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Account]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Account:
    """Build a account from a CSV/ERP row (missing columns become None)."""
    return Account(customer=row.get("customer"), email=row.get("email"), segment=row.get("segment"), credit_limit=row.get("credit_limit"), active=row.get("active"))


def to_row(item: Account) -> dict:
    return {"customer": item.customer, "email": item.email, "segment": item.segment, "credit_limit": item.credit_limit, "active": item.active}


def validate(item: Account) -> list[str]:
    problems = []
    if item.customer in (None, ""):
        problems.append("customer is required")
    if item.email is None:
        problems.append("email is missing")
    if item.segment is None:
        problems.append("segment is missing")
    return problems


def summary(items: list[Account]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_email": sum(1 for i in items if i.email is None)}
