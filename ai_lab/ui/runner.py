"""RunManager: runs one orchestrator job at a time in a background thread.

It captures the orchestrator's progress lines for the UI and turns the
policy's ASK decisions into approvals the user answers from the browser.
"""

from __future__ import annotations

import asyncio
import itertools
import threading
import time
import traceback
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from ..errors import AILabError

MAX_LINES = 5000
APPROVAL_TIMEOUT = 15 * 60  # seconds; unanswered approvals are rejected


class BusyError(AILabError):
    pass


@dataclass
class Approval:
    id: int
    question: str
    created: float
    event: threading.Event
    answer: bool = False


class RunManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._lines: list[tuple[int, str]] = []
        self._seq = itertools.count(1)
        self._approval_ids = itertools.count(1)
        self.running: str | None = None  # label of the current job
        self.pending: Approval | None = None
        self.thread: threading.Thread | None = None

    # --------------------------------------------------------------- output
    def emit(self, line: str) -> None:
        with self._lock:
            for part in str(line).splitlines() or [""]:
                self._lines.append((next(self._seq), part))
            del self._lines[:-MAX_LINES]

    def lines_since(self, since: int) -> list[tuple[int, str]]:
        with self._lock:
            return [(n, t) for n, t in self._lines if n > since]

    # ------------------------------------------------------------ approvals
    def ask(self, question: str) -> bool:
        """Called from the orchestrator thread; blocks until the user answers in the UI."""
        approval = Approval(next(self._approval_ids), question, time.time(), threading.Event())
        with self._lock:
            self.pending = approval
        self.emit("⏸  waiting for your approval in the UI...")
        answered = approval.event.wait(APPROVAL_TIMEOUT)
        with self._lock:
            self.pending = None
        if not answered:
            self.emit("   no answer: rejected")
        return approval.answer if answered else False

    def answer(self, approval_id: int, approved: bool) -> bool:
        with self._lock:
            approval = self.pending
        if approval is None or approval.id != approval_id:
            return False
        approval.answer = approved
        approval.event.set()
        self.emit(f"   {'approved' if approved else 'rejected'} by user")
        return True

    # ----------------------------------------------------------------- jobs
    def start(self, label: str, job: Callable[[], Coroutine[Any, Any, Any]]) -> None:
        with self._lock:
            if self.running:
                raise BusyError(f"'{self.running}' is still running")
            self.running = label
        self.emit(f"\n━━━━ {label} ━━━━")
        self.thread = threading.Thread(target=self._run, args=(job,), name=f"ai-lab-{label}", daemon=True)
        self.thread.start()

    def _run(self, job: Callable[[], Coroutine[Any, Any, Any]]) -> None:
        try:
            asyncio.run(job())
        except AILabError as exc:
            self.emit(f"error: {type(exc).__name__}: {exc}")
        except Exception:  # never let a crash kill the UI silently
            self.emit("unexpected error:\n" + traceback.format_exc(limit=5))
        finally:
            with self._lock:
                self.running = None
                if self.pending:
                    self.pending.event.set()
                    self.pending = None
