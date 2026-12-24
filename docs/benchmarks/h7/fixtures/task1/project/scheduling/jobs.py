"""Nightly jobs."""

from dataclasses import dataclass, field


@dataclass
class Job:
    name: object = None
    cron: object = None
    last_run: object = None
    status: object = None
    retries: object = None
    tags: list = field(default_factory=list)


class JobStore:
    """In-memory store of jobs, keyed by name."""

    def __init__(self):
        self._items: dict = {}

    def add(self, item: Job) -> None:
        if item.name in self._items:
            raise ValueError(f"duplicate name: {item.name}")
        self._items[item.name] = item

    def get(self, name) -> Job:
        return self._items[name]

    def remove(self, key) -> None:
        self._items.pop(key, None)

    def find(self, **criteria) -> list[Job]:
        return [item for item in self._items.values()
                if all(getattr(item, k, None) == v for k, v in criteria.items())]

    def count(self) -> int:
        return len(self._items)

    def tagged(self, tag: str) -> list:
        return [item for item in self._items.values() if tag in item.tags]


def from_row(row: dict) -> Job:
    """Build a job from a CSV/ERP row (missing columns become None)."""
    return Job(name=row.get("name"), cron=row.get("cron"), last_run=row.get("last_run"), status=row.get("status"), retries=row.get("retries"))


def to_row(item: Job) -> dict:
    return {"name": item.name, "cron": item.cron, "last_run": item.last_run, "status": item.status, "retries": item.retries}


def validate(item: Job) -> list[str]:
    problems = []
    if item.name in (None, ""):
        problems.append("name is required")
    if item.cron is None:
        problems.append("cron is missing")
    if item.last_run is None:
        problems.append("last_run is missing")
    return problems


def summary(items: list[Job]) -> dict:
    """Counts used by the back-office dashboards."""
    return {"total": len(items), "with_tags": sum(1 for i in items if i.tags),
            "missing_cron": sum(1 for i in items if i.cron is None)}
