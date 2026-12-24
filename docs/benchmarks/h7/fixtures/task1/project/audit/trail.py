"""Audit trail."""

from dataclasses import dataclass, field


@dataclass
class AuditEvent:
    actor: object = None
    action: object = None
    target: object = None
    at: object = None
    detail: object = None
    tags: list = field(default_factory=list)


class AuditEventStore:
    """In-memory store of audit events, keyed by actor."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: AuditEvent) -> None:
        if item.actor in self._items:
            raise ValueError(f"duplicate actor: {item.actor}")
        self._items[item.actor] = item

    def get(self, actor) -> AuditEvent:
        return self._items[actor]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[AuditEvent]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> AuditEvent:
    """Build a audit event from a CSV/ERP row (missing columns become None)."""
    return AuditEvent(actor=row.get("actor"), action=row.get("action"), target=row.get("target"), at=row.get("at"), detail=row.get("detail"))


def to_row(item: AuditEvent) -> dict:
    return {"actor": item.actor, "action": item.action, "target": item.target, "at": item.at, "detail": item.detail}


def validate(item: AuditEvent) -> list[str]:
    problems = []
    if item.actor in (None, ""):
        problems.append("actor is required")
    if item.action is None:
        problems.append("action is missing")
    if item.target is None:
        problems.append("target is missing")
    return problems


def summary(items: list[AuditEvent]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_action": sum(1 for i in items if i.action is None)}
