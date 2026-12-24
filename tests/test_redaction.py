"""B1 (R1): secret redaction for what agents receive (diffs today, tools next)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.agents.security import SecurityAgent
from ai_lab.orchestrator import Orchestrator
from ai_lab.secret_guard import REDACTED, Redactor, redaction_note

KEY = "sk-proj-Zx81kQm2Lp9Vt4Rw7Yb3Nc6D"


@pytest.mark.parametrize(("line", "redacted", "count"), [
    (f"+API_KEY={KEY}", f"+API_KEY={REDACTED}", 1),
    ("+API_KEY=abcdef123456", f"+API_KEY={REDACTED}", 1),
    ('password = "correct-horse-battery"', f'password = "{REDACTED}"', 1),
    ('db_password: "hunter2hunter2"', f'db_password: "{REDACTED}"', 1),
    ("password = get_password()", "password = get_password()", 0),            # code, not a literal
    ('secret_key = os.environ["SECRET_KEY"]', 'secret_key = os.environ["SECRET_KEY"]', 0),
    ("MAX_TOKENS=150000", "MAX_TOKENS=150000", 0),                              # numbers are not secrets
    ("DEBUG_TOKEN=true", "DEBUG_TOKEN=true", 0),
])
def test_redactor_literal_values_only(line, redacted, count):
    assert Redactor().apply(line) == (redacted, count)


def test_redaction_note_mentions_count():
    note = redaction_note(2, "diff")
    assert "2 secret value(s)" in note and REDACTED in note


# ------------------------------------------------ diffs seen by agents
LEAKY = f"""SUMMARY: client
<<<FILE: client.py
API_KEY = "{KEY}"


def auth_header():
    return {{"Authorization": "Bearer " + API_KEY}}
FILE>>>
<<<FILE: settings.cfg
API_KEY={KEY}
FILE>>>
<<<FILE: test_client.py
from client import auth_header

def test_header():
    assert auth_header()["Authorization"].startswith("Bearer ")
FILE>>>
"""
FIXED = """SUMMARY: read key from env
<<<FILE: client.py
import os

API_KEY = os.environ.get("API_KEY", "")


def auth_header():
    return {"Authorization": "Bearer " + API_KEY}
FILE>>>
<<<DELETE: settings.cfg>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})
NO_FINDINGS = json.dumps({"summary": "fine", "findings": []})


@needs_git
def test_diff_with_api_key_reaches_reviewer_and_security_redacted(settings):
    reviewer_llm = ScriptedLLM([APPROVE, APPROVE])
    security_llm = ScriptedLLM([NO_FINDINGS, NO_FINDINGS])
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([LEAKY, FIXED])),
                        reviewer=ReviewerAgent(reviewer_llm), security=SecurityAgent(security_llm),
                        out=lambda _: None)
    state = asyncio.run(orch.run("api client", use_planner=False))

    reviewer_prompt = reviewer_llm.calls[0]["messages"][0]["content"]
    security_prompt = security_llm.calls[0]["messages"][0]["content"]
    for prompt in (reviewer_prompt, security_prompt):
        assert KEY not in prompt                       # the secret never reaches either model
        assert f"API_KEY = \"{REDACTED}\"" in prompt   # the assignment is still visible, value masked
        assert f"API_KEY={REDACTED}" in prompt
        assert "secret value(s) were redacted" in prompt
    # The static scanner still sees the real file and blocks the phase until the key is removed.
    assert state.iterations[0]["security"]["blocking"] >= 1
    assert state.status == "completed"
    assert KEY not in (settings.logs_dir / "agents.log").read_text(encoding="utf-8")
    # Scanner evidence is persisted (state, VERIFICATION.md committed to the project): it must be redacted too.
    assert KEY not in (settings.state_dir / "runtime.json").read_text(encoding="utf-8")
    verification = settings.workspace / ".project" / "phases" / "01-implementation" / "VERIFICATION.md"
    assert KEY not in verification.read_text(encoding="utf-8")


def test_scanner_evidence_is_redacted(tmp_path):
    from ai_lab.execution import Workspace
    from ai_lab.security import SecurityScanner
    ws = Workspace(tmp_path)
    ws.write_file("app.py", f'API_KEY = "{KEY}"\n')
    findings = SecurityScanner(ws).scan()
    assert findings and all(KEY not in f.evidence for f in findings)
    assert any(REDACTED in f.evidence for f in findings)


@needs_git
def test_secret_never_enters_git_history_even_if_phase_is_blocked(settings):
    import subprocess
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([LEAKY, FIXED])),
                        reviewer=ReviewerAgent(ScriptedLLM([APPROVE, APPROVE])),
                        security=SecurityAgent(ScriptedLLM([NO_FINDINGS, NO_FINDINGS])), out=lambda _: None)
    state = asyncio.run(orch.run("api client", use_planner=False))
    first, second = state.iterations[0], state.iterations[1]
    assert first.get("commit") is None and "client.py" in first["checkpoint_withheld"]  # withheld, recorded
    assert second.get("commit")  # the clean version is committed
    history = subprocess.run(["git", "-C", str(settings.workspace), "log", "-p", "--all"],
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert KEY not in history and "os.environ.get" in history
    assert state.status == "completed"
