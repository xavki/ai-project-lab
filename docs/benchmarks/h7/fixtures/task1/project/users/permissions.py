"""Back-office permissions."""

from dataclasses import dataclass, field


@dataclass
class Permission:
    role: object = None
    resource: object = None
    action: object = None
    allowed: object = None
    scope: object = None
    tags: list = field(default_factory=list)


class PermissionStore:
    """In-memory store of permissions, keyed by role."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Permission) -> None:
        if item.role in self._items:
            raise ValueError(f"duplicate role: {item.role}")
        self._items[item.role] = item

    def get(self, role) -> Permission:
        return self._items[role]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Permission]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Permission:
    """Build a permission from a CSV/ERP row (missing columns become None)."""
    return Permission(role=row.get("role"), resource=row.get("resource"), action=row.get("action"), allowed=row.get("allowed"), scope=row.get("scope"))


def to_row(item: Permission) -> dict:
    return {"role": item.role, "resource": item.resource, "action": item.action, "allowed": item.allowed, "scope": item.scope}


def validate(item: Permission) -> list[str]:
    problems = []
    if item.role in (None, ""):
        problems.append("role is required")
    if item.resource is None:
        problems.append("resource is missing")
    if item.action is None:
        problems.append("action is missing")
    return problems


def summary(items: list[Permission]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_resource": sum(1 for i in items if i.resource is None)}
