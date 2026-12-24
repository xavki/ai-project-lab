"""Orphan 'running' state: detected on startup and marked interrupted (resumable)."""

import subprocess
import sys

from ai_lab.orchestrator import RunState, StateStore
from ai_lab.orchestrator.loop import RESUMABLE
from ai_lab.orchestrator.state import pid_alive


def _running(tmp_path):
    store = StateStore(tmp_path)
    store.save(RunState(run_id="run_x", goal="g", mode="autonomous", status="running", phase="01-a"))
    return store


def test_running_without_owner_becomes_interrupted(tmp_path):
    store = _running(tmp_path)  # no lock file at all (process killed before writing it, or older version)
    state = store.load()
    assert state.status == "interrupted" and "ended unexpectedly" in state.stop_reason
    assert store.load().status == "interrupted"  # persisted
    assert "interrupted" in RESUMABLE and state.phase == "01-a"


def test_dead_owner_pid_becomes_interrupted(tmp_path):
    store = _running(tmp_path)
    proc = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                          check=True)
    dead = int(proc.stdout)
    assert not pid_alive(dead)
    store.lock.write_text(f'{{"pid": {dead}, "run_id": "run_x"}}')
    assert store.load().status == "interrupted"


def test_live_owner_keeps_running(tmp_path):
    store = _running(tmp_path)
    store.acquire("run_x")  # this very process owns it
    assert store.load().status == "running"
    store.release()
    assert store.load().status == "interrupted"


def test_pid_alive_basics():
    import os
    assert pid_alive(os.getpid()) and not pid_alive(0) and not pid_alive(-1)
