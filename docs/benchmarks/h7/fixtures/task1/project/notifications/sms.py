"""SMS notifications."""

from dataclasses import dataclass, field


@dataclass
class Sms:
    to: object = None
    text: object = None
    provider: object = None
    sent: object = None
    retries: object = None
    tags: list = field(default_factory=list)


class SmsStore:
    """In-memory store of smss, keyed by to."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Sms) -> None:
        if item.to in self._items:
            raise ValueError(f"duplicate to: {item.to}")
        self._items[item.to] = item

    def get(self, to) -> Sms:
        return self._items[to]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Sms]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Sms:
    """Build a sms from a CSV/ERP row (missing columns become None)."""
    return Sms(to=row.get("to"), text=row.get("text"), provider=row.get("provider"), sent=row.get("sent"), retries=row.get("retries"))


def to_row(item: Sms) -> dict:
    return {"to": item.to, "text": item.text, "provider": item.provider, "sent": item.sent, "retries": item.retries}


def validate(item: Sms) -> list[str]:
    problems = []
    if item.to in (None, ""):
        problems.append("to is required")
    if item.text is None:
        problems.append("text is missing")
    if item.provider is None:
        problems.append("provider is missing")
    return problems


def summary(items: list[Sms]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_text": sum(1 for i in items if i.text is None)}
