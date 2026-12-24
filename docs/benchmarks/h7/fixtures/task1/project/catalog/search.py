"""Catalog search."""

from dataclasses import dataclass, field


@dataclass
class SearchHit:
    sku: object = None
    score: object = None
    matched_field: object = None
    boost: object = None
    position: object = None
    tags: list = field(default_factory=list)


class SearchHitStore:
    """In-memory store of search hits, keyed by sku."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: SearchHit) -> None:
        if item.sku in self._items:
            raise ValueError(f"duplicate sku: {item.sku}")
        self._items[item.sku] = item

    def get(self, sku) -> SearchHit:
        return self._items[sku]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[SearchHit]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> SearchHit:
    """Build a search hit from a CSV/ERP row (missing columns become None)."""
    return SearchHit(sku=row.get("sku"), score=row.get("score"), matched_field=row.get("matched_field"), boost=row.get("boost"), position=row.get("position"))


def to_row(item: SearchHit) -> dict:
    return {"sku": item.sku, "score": item.score, "matched_field": item.matched_field, "boost": item.boost, "position": item.position}


def validate(item: SearchHit) -> list[str]:
    problems = []
    if item.sku in (None, ""):
        problems.append("sku is required")
    if item.score is None:
        problems.append("score is missing")
    if item.matched_field is None:
        problems.append("matched_field is missing")
    return problems


def summary(items: list[SearchHit]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_score": sum(1 for i in items if i.score is None)}
