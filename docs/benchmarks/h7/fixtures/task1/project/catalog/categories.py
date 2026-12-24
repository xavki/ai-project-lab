"""Product categories."""

from dataclasses import dataclass, field


@dataclass
class Category:
    code: object = None
    name: object = None
    parent: object = None
    vat_category: object = None
    visible: object = None
    tags: list = field(default_factory=list)


class CategoryStore:
    """In-memory store of categorys, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Category) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Category:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Category]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Category:
    """Build a category from a CSV/ERP row (missing columns become None)."""
    return Category(code=row.get("code"), name=row.get("name"), parent=row.get("parent"), vat_category=row.get("vat_category"), visible=row.get("visible"))


def to_row(item: Category) -> dict:
    return {"code": item.code, "name": item.name, "parent": item.parent, "vat_category": item.vat_category, "visible": item.visible}


def validate(item: Category) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.name is None:
        problems.append("name is missing")
    if item.parent is None:
        problems.append("parent is missing")
    return problems


def summary(items: list[Category]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_name": sum(1 for i in items if i.name is None)}
