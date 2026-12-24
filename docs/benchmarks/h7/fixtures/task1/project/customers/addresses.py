"""Postal addresses."""

from dataclasses import dataclass, field


@dataclass
class Address:
    customer: object = None
    street: object = None
    city: object = None
    postcode: object = None
    country: object = None
    tags: list = field(default_factory=list)


class AddressStore:
    """In-memory store of addresss, keyed by customer."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Address) -> None:
        if item.customer in self._items:
            raise ValueError(f"duplicate customer: {item.customer}")
        self._items[item.customer] = item

    def get(self, customer) -> Address:
        return self._items[customer]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Address]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Address:
    """Build a address from a CSV/ERP row (missing columns become None)."""
    return Address(customer=row.get("customer"), street=row.get("street"), city=row.get("city"), postcode=row.get("postcode"), country=row.get("country"))


def to_row(item: Address) -> dict:
    return {"customer": item.customer, "street": item.street, "city": item.city, "postcode": item.postcode, "country": item.country}


def validate(item: Address) -> list[str]:
    problems = []
    if item.customer in (None, ""):
        problems.append("customer is required")
    if item.street is None:
        problems.append("street is missing")
    if item.city is None:
        problems.append("city is missing")
    return problems


def summary(items: list[Address]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_street": sum(1 for i in items if i.street is None)}
