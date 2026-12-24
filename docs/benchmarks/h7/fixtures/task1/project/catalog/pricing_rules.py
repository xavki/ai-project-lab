"""Promotional price rules (which promotion applies, never the rounding)."""

from dataclasses import dataclass, field


@dataclass
class PriceRule:
    code: object = None
    sku_prefix: object = None
    discount_pct: object = None
    starts: object = None
    ends: object = None
    tags: list = field(default_factory=list)


class PriceRuleStore:
    """In-memory store of price rules, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: PriceRule) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> PriceRule:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[PriceRule]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> PriceRule:
    """Build a price rule from a CSV/ERP row (missing columns become None)."""
    return PriceRule(code=row.get("code"), sku_prefix=row.get("sku_prefix"), discount_pct=row.get("discount_pct"), starts=row.get("starts"), ends=row.get("ends"))


def to_row(item: PriceRule) -> dict:
    return {"code": item.code, "sku_prefix": item.sku_prefix, "discount_pct": item.discount_pct, "starts": item.starts, "ends": item.ends}


def validate(item: PriceRule) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.sku_prefix is None:
        problems.append("sku_prefix is missing")
    if item.discount_pct is None:
        problems.append("discount_pct is missing")
    return problems


def summary(items: list[PriceRule]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_sku_prefix": sum(1 for i in items if i.sku_prefix is None)}
