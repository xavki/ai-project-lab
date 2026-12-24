"""Message templates."""

from dataclasses import dataclass, field


@dataclass
class Template:
    code: object = None
    language: object = None
    subject: object = None
    body: object = None
    version: object = None
    tags: list = field(default_factory=list)


class TemplateStore:
    """In-memory store of templates, keyed by code."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Template) -> None:
        if item.code in self._items:
            raise ValueError(f"duplicate code: {item.code}")
        self._items[item.code] = item

    def get(self, code) -> Template:
        return self._items[code]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Template]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Template:
    """Build a template from a CSV/ERP row (missing columns become None)."""
    return Template(code=row.get("code"), language=row.get("language"), subject=row.get("subject"), body=row.get("body"), version=row.get("version"))


def to_row(item: Template) -> dict:
    return {"code": item.code, "language": item.language, "subject": item.subject, "body": item.body, "version": item.version}


def validate(item: Template) -> list[str]:
    problems = []
    if item.code in (None, ""):
        problems.append("code is required")
    if item.language is None:
        problems.append("language is missing")
    if item.subject is None:
        problems.append("subject is missing")
    return problems


def summary(items: list[Template]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_language": sum(1 for i in items if i.language is None)}
