"""Retention rules."""

from dataclasses import dataclass, field


@dataclass
class RetentionRule:
    kind: object = None
    years: object = None
    legal_basis: object = None
    purge: object = None
    active: object = None
    tags: list = field(default_factory=list)


class RetentionRuleStore:
    """In-memory store of retention rules, keyed by kind."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: RetentionRule) -> None:
        if item.kind in self._items:
            raise ValueError(f"duplicate kind: {item.kind}")
        self._items[item.kind] = item

    def get(self, kind) -> RetentionRule:
        return self._items[kind]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[RetentionRule]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> RetentionRule:
    """Build a retention rule from a CSV/ERP row (missing columns become None)."""
    return RetentionRule(kind=row.get("kind"), years=row.get("years"), legal_basis=row.get("legal_basis"), purge=row.get("purge"), active=row.get("active"))


def to_row(item: RetentionRule) -> dict:
    return {"kind": item.kind, "years": item.years, "legal_basis": item.legal_basis, "purge": item.purge, "active": item.active}


def validate(item: RetentionRule) -> list[str]:
    problems = []
    if item.kind in (None, ""):
        problems.append("kind is required")
    if item.years is None:
        problems.append("years is missing")
    if item.legal_basis is None:
        problems.append("legal_basis is missing")
    return problems


def summary(items: list[RetentionRule]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_years": sum(1 for i in items if i.years is None)}
