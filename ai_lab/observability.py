"""Structured JSON-lines event logs, one file per category, keyed by run_id."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .secret_guard import Redactor

CATEGORIES = ("system", "agents", "commands", "tests", "review", "git")
MAX_FIELD_CHARS = 2000


def new_run_id(history_dir: Path) -> str:
    stamp = datetime.now().strftime("run_%Y_%m_%d")
    existing = list(history_dir.glob(f"{stamp}_*.json")) if history_dir.is_dir() else []
    return f"{stamp}_{len(existing) + 1:03d}"


def _clip(value: Any, limit: int) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"... [{len(value) - limit} chars truncated]"
    if isinstance(value, dict):
        return {k: _clip(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v, limit) for v in value]
    return value


class EventLog:
    def __init__(self, logs_dir: Path, run_id: str, redactor: Redactor, *, debug: bool = False):
        self.logs_dir = logs_dir
        self.run_id = run_id
        self.redact = redactor
        self.debug = debug
        self.phase: str | None = None
        self._lock = threading.Lock()
        logs_dir.mkdir(parents=True, exist_ok=True)

    def event(self, category: str, action: str, *, agent: str | None = None,
              provider: str | None = None, model: str | None = None,
              result: Any = None, duration: float | None = None, **extra: Any) -> None:
        if category not in CATEGORIES:
            category = "system"
        record = {
            "run_id": self.run_id,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "phase": self.phase,
            "agent": agent,
            "provider": provider,
            "model": model,
            "action": action,
            "result": result,
            "duration": round(duration, 3) if duration is not None else None,
        }
        record.update(extra)
        record = {k: v for k, v in record.items() if v is not None}
        if not self.debug:
            record = _clip(record, MAX_FIELD_CHARS)
        # Values first (the serialized form escapes quotes), then the whole line as a second pass.
        line = self.redact(json.dumps(self.redact.value(record), ensure_ascii=False, default=str))
        with self._lock, open(self.logs_dir / f"{category}.log", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
