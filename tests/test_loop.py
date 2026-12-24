"""End-to-end loop with scripted models: real workspace, real pytest, real git."""

import asyncio
import json
import subprocess

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.execution import CommandPolicy, Sandbox, TerminalExecutor, Workspace
from ai_lab.orchestrator import Orchestrator, StateStore
from ai_lab.validation import TestRunner
from ai_lab.vcs import GitManager
from conftest import ScriptedLLM, needs_git

BUGGY = """SUMMARY: add calculator
<<<FILE: calc.py
def add(a, b):
    return a - b
FILE>>>
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(2, 3) == 5
FILE>>>
<<<FILE: .env
API_KEY=leak
FILE>>>
<<<COMMAND: rm -rf />>>
"""
FIXED = """SUMMARY: fix add
<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>
"""
REJECT = json.dumps({"approved": False, "score": 9, "summary": "missing docstring test",
                     "issues": [{"severity": "medium", "category": "tests", "file": "calc.py",
                                 "description": "no negative numbers test", "suggested_fix": "add one"}]})
WITH_NEGATIVE = """SUMMARY: add negative test
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(2, 3) == 5

def test_add_negative():
    assert add(-2, -3) == -5
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "done", "issues": []})


def _log(text):
    pass


@needs_git
def test_full_loop_fix_review_and_approve(settings):
    dev_llm = ScriptedLLM([BUGGY, FIXED, WITH_NEGATIVE])
    rev_llm = ScriptedLLM([REJECT, APPROVE])
    settings.max_iterations = 5
    orch = Orchestrator(settings, developer=DeveloperAgent(dev_llm), reviewer=ReviewerAgent(rev_llm), out=_log)
    state = asyncio.run(orch.run("Create a calculator with add()"))

    assert state.status == "completed", state.stop_reason
    assert state.iteration == 3
    it1, it2, it3 = state.iterations
    assert it1["tests"]["passed"] is False and "review" not in it1  # red tests never reach the reviewer
    assert it2["review"]["approved"] is False
    assert it3["review"]["approved"] is True

    # Feedback reached the developer: failing test in iteration 2, review issue in iteration 3.
    ctx2 = dev_llm.calls[1]["messages"][0]["content"]
    assert "Failing tests" in ctx2 and "rm -rf /" in ctx2 and ".env" in ctx2
    assert "no negative numbers test" in dev_llm.calls[2]["messages"][0]["content"]

    ws = settings.workspace
    assert not (ws / ".env").exists()  # secret write refused
    log = subprocess.run(["git", "-C", str(ws), "log", "--oneline"], capture_output=True, text=True).stdout
    assert "ai-lab: fix add" in log and "ai-lab: add negative test" in log
    assert "add calculator" not in log  # red iteration not committed in checkpoint mode

    saved = StateStore(settings.state_dir).load()
    assert saved.status == "completed" and saved.run_id == state.run_id
    assert (settings.logs_dir / "commands.log").read_text(encoding="utf-8").count("command_denied") == 1


@needs_git
def test_resume_continues_from_saved_state(settings):
    settings.max_iterations = 1
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([BUGGY])),
                        reviewer=ReviewerAgent(ScriptedLLM([])), out=_log)
    state = asyncio.run(orch.run("calculator"))
    assert state.status == "failed" and state.feedback["test_failures"]

    settings.max_iterations = 3
    dev = ScriptedLLM([FIXED])
    orch2 = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM([APPROVE])),
                         out=_log)
    resumed = asyncio.run(orch2.resume())
    assert resumed.status == "completed" and resumed.run_id == state.run_id and resumed.iteration == 2
    assert "Failing tests" in dev.calls[0]["messages"][0]["content"]


def test_dry_run_modifies_nothing(lab_home):
    from ai_lab.config import load_settings
    settings = load_settings(lab_home, mode="dry-run")
    lines = []
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([BUGGY])),
                        reviewer=ReviewerAgent(ScriptedLLM([])), out=lines.append)
    state = asyncio.run(orch.run("calculator"))
    assert state.status == "dry-run"
    assert not any(settings.workspace.iterdir())
    assert any("would run    rm -rf /" in line and "deny" in line for line in lines)


def test_stop_flag_stops_before_next_iteration(settings):
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([])), reviewer=ReviewerAgent(ScriptedLLM([])),
                        out=_log)
    orch.store.request_stop()
    orch.store.clear_stop = lambda: None  # keep the flag set for this test
    state = asyncio.run(orch.run("anything"))
    assert state.status == "stopped" and state.iteration == 0


@needs_git
def test_git_never_commits_secrets(tmp_path):
    git = GitManager(tmp_path / "p")
    git.ensure_repo()
    (git.root / "app.py").write_text("x = 1\n")
    (git.root / "prod.pem").write_text("-----BEGIN PRIVATE KEY-----")
    (git.root / "config").mkdir()
    (git.root / "config" / "credentials.json").write_text("{}")
    # force the secret past .gitignore to test the second barrier
    (git.root / ".gitignore").write_text("")
    sha = git.checkpoint("initial")
    files = subprocess.run(["git", "-C", str(git.root), "ls-files"], capture_output=True, text=True).stdout.split()
    assert sha and "app.py" in files and "prod.pem" not in files and "config/credentials.json" not in files
    assert git.checkpoint("nothing changed") is None


def test_test_runner_detects_and_reports(tmp_path):
    ws = Workspace(tmp_path / "p")
    ws.ensure()
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root), Sandbox(), mode="autonomous", timeout=120)
    runner = TestRunner(ws, terminal)
    assert runner.run().passed is None
    ws.write_file("test_x.py", "def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n")
    report = runner.run()
    assert report.passed is False and report.frameworks == ["pytest"]
    assert any("test_bad" in f for f in report.failures)
