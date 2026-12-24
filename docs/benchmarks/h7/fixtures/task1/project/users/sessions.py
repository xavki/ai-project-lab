"""Back-office sessions."""

from dataclasses import dataclass, field


@dataclass
class Session:
    user: object = None
    started: object = None
    expires: object = None
    ip: object = None
    active: object = None
    tags: list = field(default_factory=list)


class SessionStore:
    """In-memory store of sessions, keyed by user."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Session) -> None:
        if item.user in self._items:
            raise ValueError(f"duplicate user: {item.user}")
        self._items[item.user] = item

    def get(self, user) -> Session:
        return self._items[user]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Session]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Session:
    """Build a session from a CSV/ERP row (missing columns become None)."""
    return Session(user=row.get("user"), started=row.get("started"), expires=row.get("expires"), ip=row.get("ip"), active=row.get("active"))


def to_row(item: Session) -> dict:
    return {"user": item.user, "started": item.started, "expires": item.expires, "ip": item.ip, "active": item.active}


def validate(item: Session) -> list[str]:
    problems = []
    if item.user in (None, ""):
        problems.append("user is required")
    if item.started is None:
        problems.append("started is missing")
    if item.expires is None:
        problems.append("expires is missing")
    return problems


def summary(items: list[Session]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_started": sum(1 for i in items if i.started is None)}
