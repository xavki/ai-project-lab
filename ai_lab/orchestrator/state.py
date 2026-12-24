"""Persistent run state (state/runtime.json + state/history/<run_id>.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..secret_guard import Redactor

ACTIVE = ("running",)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class RunState:
    run_id: str
    goal: str
    mode: str
    status: str = "running"  # planned | running | completed | failed | stopped | error | dry-run
    phase: str | None = None  # id of the current phase
    iteration: int = 0  # total iterations across all phases
    phase_index: int = 0
    roadmap: dict | None = None  # planning.Roadmap.to_dict(); phases carry their own status
    baseline_commit: str | None = None
    phase_baseline: str | None = None  # HEAD when the current phase started (review diff base)
    knowledge: str | None = None
    rtk: str | None = None
    dep_audit_baseline: list[str] | None = None  # dependency vulnerabilities known when the phase started
    last_commit: str | None = None
    feedback: dict | None = None  # Feedback for the next iteration (enables resume)
    iterations: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    stop_reason: str | None = None
    created_at: str = field(default_factory=now)
    updated_at: str = field(default_factory=now)

    def record_error(self, kind: str, message: str) -> None:
        self.errors.append({"iteration": self.iteration, "type": kind, "message": message[:2000], "at": now()})


def pid_alive(pid: int) -> bool:
    """Is this process still running? (Never uses os.kill(pid, 0): on Windows that sends CTRL+C.)"""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class StateStore:
    def __init__(self, state_dir: Path, redactor: Redactor | None = None):
        self.dir = state_dir
        # State keeps model replies, review/security texts and exception messages: never their secrets.
        self.redactor = redactor or Redactor()
        self.history = state_dir / "history"
        self.runtime = state_dir / "runtime.json"
        self.stop_flag = state_dir / "STOP"

    def save(self, state: RunState) -> None:
        state.updated_at = now()
        self.history.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.redactor.value(asdict(state)), indent=2, ensure_ascii=False)
        for path in (self.runtime, self.history / f"{state.run_id}.json"):
            tmp = path.with_suffix(".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, path)  # atomic: a crash never leaves half-written state

    def load(self) -> RunState | None:
        if not self.runtime.is_file():
            return None
        data = json.loads(self.runtime.read_text(encoding="utf-8"))
        known = RunState.__dataclass_fields__
        state = RunState(**{k: v for k, v in data.items() if k in known})
        if state.status == "running" and not self.owner_alive():
            # The process that was running this crashed / was killed / the UI restarted: say so, keep it resumable.
            state.status = "interrupted"
            state.stop_reason = "the process running this job ended unexpectedly (detected on startup); use resume"
            self.save(state)
        return state

    # ------------------------------------------------ running-process lock
    @property
    def lock(self) -> Path:
        return self.dir / "RUNNING"

    def acquire(self, run_id: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock.write_text(json.dumps({"pid": os.getpid(), "run_id": run_id, "since": now()}), encoding="utf-8")

    def release(self) -> None:
        self.lock.unlink(missing_ok=True)

    def owner_alive(self) -> bool:
        try:
            pid = int(json.loads(self.lock.read_text(encoding="utf-8"))["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return pid_alive(pid)

    def request_stop(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.stop_flag.write_text(now(), encoding="utf-8")

    def stop_requested(self) -> bool:
        return self.stop_flag.exists()

    def clear_stop(self) -> None:
        self.stop_flag.unlink(missing_ok=True)
