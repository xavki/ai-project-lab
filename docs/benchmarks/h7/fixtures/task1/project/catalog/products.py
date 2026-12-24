"""Product catalog."""

from dataclasses import dataclass, field


@dataclass
class Product:
    sku: object = None
    name: object = None
    category: object = None
    unit_price: object = None
    active: object = None
    tags: list = field(default_factory=list)


class ProductStore:
    """In-memory store of products, keyed by sku."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Product) -> None:
        if item.sku in self._items:
            raise ValueError(f"duplicate sku: {item.sku}")
        self._items[item.sku] = item

    def get(self, sku) -> Product:
        return self._items[sku]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Product]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Product:
    """Build a product from a CSV/ERP row (missing columns become None)."""
    return Product(sku=row.get("sku"), name=row.get("name"), category=row.get("category"), unit_price=row.get("unit_price"), active=row.get("active"))


def to_row(item: Product) -> dict:
    return {"sku": item.sku, "name": item.name, "category": item.category, "unit_price": item.unit_price, "active": item.active}


def validate(item: Product) -> list[str]:
    problems = []
    if item.sku in (None, ""):
        problems.append("sku is required")
    if item.name is None:
        problems.append("name is missing")
    if item.category is None:
        problems.append("category is missing")
    return problems


def summary(items: list[Product]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_name": sum(1 for i in items if i.name is None)}
