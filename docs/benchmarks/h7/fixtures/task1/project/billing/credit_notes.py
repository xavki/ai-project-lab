"""Credit notes of ARCHIVED invoices."""

from dataclasses import dataclass, field


@dataclass
class CreditNote:
    number: object = None
    invoice: object = None
    reason: object = None
    lines: object = None
    issued: object = None
    tags: list = field(default_factory=list)


class CreditNoteStore:
    """In-memory store of credit notes, keyed by number."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: CreditNote) -> None:
        if item.number in self._items:
            raise ValueError(f"duplicate number: {item.number}")
        self._items[item.number] = item

    def get(self, number) -> CreditNote:
        return self._items[number]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[CreditNote]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> CreditNote:
    """Build a credit note from a CSV/ERP row (missing columns become None)."""
    return CreditNote(number=row.get("number"), invoice=row.get("invoice"), reason=row.get("reason"), lines=row.get("lines"), issued=row.get("issued"))


def to_row(item: CreditNote) -> dict:
    return {"number": item.number, "invoice": item.invoice, "reason": item.reason, "lines": item.lines, "issued": item.issued}


def validate(item: CreditNote) -> list[str]:
    problems = []
    if item.number in (None, ""):
        problems.append("number is required")
    if item.invoice is None:
        problems.append("invoice is missing")
    if item.reason is None:
        problems.append("reason is missing")
    return problems


def summary(items: list[CreditNote]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_invoice": sum(1 for i in items if i.invoice is None)}
