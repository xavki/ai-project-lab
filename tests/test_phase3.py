"""Phase 3: skills (+ECC), security (static + agent), acceptance criteria, final report, Gemini CLI."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_lab.agents import DeveloperAgent, ReviewerAgent, parse_review
from ai_lab.agents.security import SecurityAgent, parse_security
from ai_lab.config import load_settings
from ai_lab.errors import RateLimitError
from ai_lab.execution import CommandPolicy, Sandbox, TerminalExecutor, Workspace
from ai_lab.integrations.claude.everything_claude_code import EverythingClaudeCode, find_ecc
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.evaluator import evaluate
from ai_lab.providers.gemini_cli import GeminiCLIProvider
from ai_lab.security import SecurityScanner, blocking
from ai_lab.skills import Guidance, SkillRegistry, parse_frontmatter
from ai_lab.validation import TestReport, TestRunner
from conftest import REPO_ROOT, ScriptedLLM, needs_git


# ------------------------------------------------------------------ skills
def test_parse_frontmatter_scalars_and_lists():
    meta, body = parse_frontmatter('---\nname: x\ndescription: "a: b"\npaths:\n  - "**/*.py"\n  - "*.pyi"\n---\nbody')
    assert meta == {"name": "x", "description": "a: b", "paths": ["**/*.py", "*.pyi"]} and body == "body"


def test_skill_selection_uses_triggers_extensions_and_roles():
    registry = SkillRegistry.from_dir(REPO_ROOT / "skills")
    assert {"tdd", "fastapi", "secure-coding", "react"} <= set(registry.names())
    chosen = [s.name for s in registry.select("Build a FastAPI endpoint", ["app/main.py"], "developer")]
    assert "fastapi" in chosen and "react" not in chosen
    assert "python-testing" in [s.name for s in registry.select("anything", ["a.py"], "developer", max_skills=9)]
    assert [s.name for s in registry.select("Build a FastAPI endpoint", [], "security")] == ["secure-coding"]


@pytest.fixture
def fake_ecc(tmp_path):
    root = tmp_path / "ecc" / "2.0.0"
    (root / "skills" / "fastapi-patterns").mkdir(parents=True)
    (root / "skills" / "fastapi-patterns" / "SKILL.md").write_text(
        "---\nname: fastapi-patterns\ndescription: ECC fastapi\n---\nUSE ECC LIFESPAN HANDLERS", encoding="utf-8")
    (root / "rules" / "python").mkdir(parents=True)
    (root / "rules" / "python" / "security.md").write_text(
        '---\npaths:\n  - "**/*.py"\n---\nPY RULE: use bandit', encoding="utf-8")
    (root / "rules" / "typescript").mkdir(parents=True)
    (root / "rules" / "typescript" / "security.md").write_text("TS RULE", encoding="utf-8")
    return root


def _guidance(lab_home, ecc_root, mode):
    shutil.copytree(REPO_ROOT / "skills", lab_home / "skills")
    return Guidance(load_settings(lab_home, overrides={"ECC_ENABLED": "true", "ECC_PATH": str(ecc_root),
                                                        "ECC_SKILLS": mode}))


def test_guidance_appends_or_prefers_ecc(lab_home, fake_ecc):
    text, names = _guidance(lab_home, fake_ecc, "append").for_role("developer", "FastAPI api", ["app/main.py"])
    assert "fastapi" in names and "USE ECC LIFESPAN HANDLERS" in text and "Depends" in text  # native + ECC
    assert "PY RULE" in text and "TS RULE" not in text  # only the project's languages
    assert find_ecc(str(fake_ecc)) == fake_ecc and find_ecc(str(fake_ecc / "missing")) is None


def test_guidance_prefer_and_off(tmp_path, fake_ecc):
    for mode, expect_native in (("prefer", False), ("off", True)):
        home = tmp_path / mode
        shutil.copytree(REPO_ROOT / "skills", home / "skills")
        g = Guidance(load_settings(home, overrides={"ECC_ENABLED": "true", "ECC_PATH": str(fake_ecc),
                                                    "ECC_SKILLS": mode, "RTK_ENABLED": "false"}))
        text, _ = g.for_role("developer", "FastAPI api", ["main.py"])
        assert ("Depends" in text) is expect_native
        assert ("USE ECC LIFESPAN HANDLERS" in text) is (mode == "prefer")


def test_ecc_rejects_path_tricks(fake_ecc):
    assert EverythingClaudeCode(fake_ecc).skill("../../etc") is None


# ----------------------------------------------------------------- scanner
def test_static_scanner_finds_real_problems_only(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("app/db.py", 'def find(cur, name):\n    cur.execute(f"SELECT * FROM u WHERE n=\'{name}\'")\n')
    ws.write_file("app/run.py", "import subprocess\nsubprocess.run(cmd, shell=True)\n# os.system('x') in a comment\n")
    ws.write_file("app/config.py", 'API_KEY = "sk-proj-abcdefghijklmnopqrstuvwx"\n')
    ws.write_file("tests/test_auth.py", 'password = "correct-horse-battery"\n')
    ws.write_file("app/clean.py", "import os\n\nKEY = os.environ['API_KEY']\n")
    findings = SecurityScanner(ws).scan()
    by_rule = {(f.rule, f.file): f for f in findings}
    assert ("py-sql-format", "app/db.py") in by_rule
    assert ("py-shell-true", "app/run.py") in by_rule and ("py-os-system", "app/run.py") not in by_rule
    assert by_rule[("exposed-token", "app/config.py")].severity == "critical"
    assert by_rule[("hardcoded-credential", "tests/test_auth.py")].severity == "low"  # fixtures never block
    assert not [f for f in findings if f.file == "app/clean.py"]
    assert {f.file for f in blocking(findings)} == {"app/db.py", "app/run.py", "app/config.py"}


# --------------------------------------------------------- security agent
DIFF = """+++ b/app/files.py
+def read(name):
+    return open(os.path.join(BASE, name)).read()
"""


def test_security_agent_discards_findings_without_evidence():
    reply = json.dumps({"summary": "s", "findings": [
        {"severity": "high", "category": "path-traversal", "file": "app/files.py", "line": 2,
         "description": "name can contain ..", "evidence": "open(os.path.join(BASE, name))"},
        {"severity": "critical", "category": "injection", "file": "app/sql.py", "line": 9,
         "description": "invented SQL injection", "evidence": "cursor.execute(query % user)"},
    ]})
    result = parse_security(reply, DIFF)
    assert [f.category for f in result.findings] == ["path-traversal"] and result.discarded == 1


# ------------------------------------------------------ criteria & checks
def test_reviewer_criteria_block_approval():
    review = parse_review(json.dumps({"approved": True, "score": 9, "summary": "ok", "issues": [],
                                      "criteria": [{"criterion": "add works", "met": True, "evidence": "test_add"},
                                                   {"criterion": "persists", "met": "false", "evidence": ""}]}))
    assert review.unmet_criteria == ["persists"]
    verdict = evaluate(review, TestReport(passed=True))
    assert not verdict.approved and "acceptance criterion not met: persists" in verdict.reasons


def test_checks_detected_only_when_installed_and_configured(tmp_path, monkeypatch):
    ws = Workspace(tmp_path)
    ws.write_file("a.py", "x = 1\n")
    ws.write_file("pyproject.toml", "[tool.mypy]\nstrict = true\n")
    runner = TestRunner(ws, TerminalExecutor(ws, CommandPolicy(ws.root), Sandbox(), mode="autonomous"))
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    assert runner.detect_checks() == []
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}" if name in ("ruff", "mypy") else None)
    assert [n for n, _ in runner.detect_checks()] == ["lint:ruff", "typecheck:mypy"]
    report = TestReport(passed=True, checks=[{"name": "typecheck:mypy", "passed": False}])
    assert not evaluate(parse_review('{"approved": true}'), report, checks_blocking=True).approved
    assert evaluate(parse_review('{"approved": true}'), report, checks_blocking=False).approved


# ------------------------------------------------------ orchestrator gate
INSECURE = """SUMMARY: runner
<<<FILE: runner.py
import subprocess


def run(cmd):
    return subprocess.run(cmd, shell=True)
FILE>>>
<<<FILE: test_runner.py
from runner import run

def test_run_exists():
    assert callable(run)
FILE>>>
"""
SECURE = """SUMMARY: no shell
<<<FILE: runner.py
import subprocess


def run(args):
    return subprocess.run(args)
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "fine", "issues": [],
                      "criteria": [{"criterion": "The goal is fully implemented", "met": True, "evidence": "runner.py"}]})
SEC_REPLY = json.dumps({"summary": "nothing new", "findings": [
    {"severity": "critical", "category": "injection", "file": "x.py", "line": 1,
     "description": "hallucinated", "evidence": "eval(user_input)"}]})


@needs_git
def test_security_gate_blocks_then_passes_and_final_report(settings):
    settings.max_iterations = 5
    dev = ScriptedLLM([INSECURE, SECURE])
    sec = ScriptedLLM([SEC_REPLY, SEC_REPLY])
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM([APPROVE, APPROVE])),
                        security=SecurityAgent(sec), out=lambda _: None)
    state = asyncio.run(orch.run("Command runner", use_planner=False))

    assert state.status == "completed", state.stop_reason
    first, second = state.iterations[0], state.iterations[1]
    assert first["security"]["blocking"] == 1 and first["security"]["discarded"] == 1
    assert any("shell=True" in r or "subprocess" in r for r in first["verdict"]["reasons"])
    assert "shell=True" in dev.calls[1]["messages"][0]["content"]  # finding reached the developer
    assert second["security"]["blocking"] == 0

    project = settings.workspace / ".project"
    verification = (project / "phases" / "01-implementation" / "VERIFICATION.md").read_text(encoding="utf-8")
    assert "## Security" in verification and "evidence: runner.py" in verification
    report = (project / "REPORT.md").read_text(encoding="utf-8")
    assert "## Definition of Done" in report and "- [x] Tests pass on the final state" in report
    assert "- [x] No critical/high security findings" in report


@needs_git
def test_security_review_off_and_missing_agent(settings):
    settings.security_review = "off"
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([INSECURE])),
                        reviewer=ReviewerAgent(ScriptedLLM([APPROVE])), out=lambda _: None)
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    assert state.status == "completed" and "security" not in state.iterations[0]


# --------------------------------------------------------------- gemini
def _proc(stdout, code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def test_gemini_cli_parsing():
    g = GeminiCLIProvider()
    assert g._parse(_proc(json.dumps({"response": "pong", "stats": {"x": 1}})), None, 1).text == "pong"
    assert g._parse(_proc("plain text answer"), "m", 1).text == "plain text answer"
    with pytest.raises(RateLimitError):
        g._parse(_proc("", 1, "Quota exceeded: RESOURCE_EXHAUSTED"), None, 1)


def test_gemini_cli_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "should-not-pass")
    env = GeminiCLIProvider()._env(tmp_path / "system.md")
    assert "GEMINI_API_KEY" not in env and env["GEMINI_SYSTEM_MD"].endswith("system.md")
