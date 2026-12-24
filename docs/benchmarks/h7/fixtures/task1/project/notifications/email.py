"""E-mail notifications."""

from dataclasses import dataclass, field


@dataclass
class Email:
    to: object = None
    subject: object = None
    template: object = None
    sent: object = None
    retries: object = None
    tags: list = field(default_factory=list)


class EmailStore:
    """In-memory store of emails, keyed by to."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Email) -> None:
        if item.to in self._items:
            raise ValueError(f"duplicate to: {item.to}")
        self._items[item.to] = item

    def get(self, to) -> Email:
        return self._items[to]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Email]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Email:
    """Build a email from a CSV/ERP row (missing columns become None)."""
    return Email(to=row.get("to"), subject=row.get("subject"), template=row.get("template"), sent=row.get("sent"), retries=row.get("retries"))


def to_row(item: Email) -> dict:
    return {"to": item.to, "subject": item.subject, "template": item.template, "sent": item.sent, "retries": item.retries}


def validate(item: Email) -> list[str]:
    problems = []
    if item.to in (None, ""):
        problems.append("to is required")
    if item.subject is None:
        problems.append("subject is missing")
    if item.template is None:
        problems.append("template is missing")
    return problems


def summary(items: list[Email]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_subject": sum(1 for i in items if i.subject is None)}
