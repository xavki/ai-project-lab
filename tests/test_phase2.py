"""Phase 2: planner, phased execution, .project artifacts, knowledge layer, RTK."""

import asyncio
import json
import os
import shutil
import subprocess
import sys

import pytest

from ai_lab.agents import DeveloperAgent, PlannerAgent, ReviewerAgent, parse_plan
from ai_lab.config import load_settings
from ai_lab.errors import AgentOutputError, SandboxError
from ai_lab.execution import Workspace
from ai_lab.integrations.rtk import RtkOptimizer, is_rtk_output_failure_line
from ai_lab.knowledge import RepoMap, create_knowledge
from ai_lab.orchestrator import Orchestrator, StateStore
from ai_lab.planning import ProjectArtifacts, Roadmap
from conftest import ScriptedLLM, needs_git

PLAN = json.dumps({
    "summary": "Calculator library in two phases",
    "requirements": [{"id": "REQ-01", "text": "add numbers"}, {"id": "REQ-02", "text": "multiply numbers"}],
    "phases": [
        {"title": "Addition", "goal": "add() with tests", "requirements": ["REQ-01", "REQ-99"],
         "acceptance_criteria": ["add(2, 3) == 5"], "tasks": ["write calc.py"]},
        {"title": "Multiplication", "goal": "mul() with tests", "requirements": ["REQ-02"],
         "acceptance_criteria": ["mul(2, 3) == 6"]},
    ],
    "risks": ["none"], "assumptions": ["integers only"],
})
PHASE1 = """SUMMARY: add()
<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(2, 3) == 5
FILE>>>
<<<FILE: .project/ROADMAP.md
hijacked
FILE>>>
"""
PHASE2 = """SUMMARY: mul()
<<<FILE: calc.py
def add(a, b):
    return a + b


def mul(a, b):
    return a * b
FILE>>>
<<<FILE: test_mul.py
from calc import mul

def test_mul():
    assert mul(2, 3) == 6
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "phase done", "issues": []})
REJECT = json.dumps({"approved": False, "score": 6, "summary": "needs work",
                     "issues": [{"severity": "high", "category": "bug", "description": "wrong"}]})


def quiet(_):
    pass


# ------------------------------------------------------------------ planner
def test_parse_plan_builds_phase_ids_and_filters_unknown_requirements():
    roadmap = parse_plan(PLAN, "calculator")
    assert [p.id for p in roadmap.phases] == ["01-addition", "02-multiplication"]
    assert roadmap.phases[0].requirements == ["REQ-01"]  # REQ-99 does not exist
    assert roadmap.assumptions == ["integers only"] and roadmap.planned_by == "planner"


def test_phase_ids_are_ascii_slugs():
    from ai_lab.planning import slugify
    assert slugify("Fundación: añadir y listar") == "fundacion-anadir-y-listar"
    assert slugify("¿¿??") == "phase"


def test_parse_plan_requires_phases():
    with pytest.raises(AgentOutputError):
        parse_plan('{"summary": "x", "phases": []}', "goal")


def test_roadmap_roundtrip_and_brief():
    roadmap = parse_plan(PLAN, "calculator")
    again = Roadmap.from_dict(json.loads(json.dumps(roadmap.to_dict())))
    assert again == roadmap
    brief = again.phases[0].brief(again.requirement_map)
    assert "REQ-01: add numbers" in brief and "add(2, 3) == 5" in brief
    assert "<- CURRENT" in again.overview("02-multiplication").splitlines()[1]


# ------------------------------------------------------------- full phases
@needs_git
def test_two_phase_run_writes_artifacts_and_commits_each_phase(settings):
    settings.max_iterations = 10
    dev = ScriptedLLM([PHASE1, PHASE2])
    rev = ScriptedLLM([APPROVE, APPROVE])
    orch = Orchestrator(settings, planner=PlannerAgent(ScriptedLLM([PLAN])), developer=DeveloperAgent(dev),
                        reviewer=ReviewerAgent(rev), out=quiet)
    state = asyncio.run(orch.run("Create a calculator"))

    assert state.status == "completed", state.stop_reason
    assert [p["status"] for p in state.roadmap["phases"]] == ["completed", "completed"]
    ws = settings.workspace
    for rel in ("STATE.md", "ROADMAP.md", "REQUIREMENTS.md", "CONTEXT.md", "roadmap.json",
                "phases/01-addition/PLAN.md", "phases/01-addition/RESEARCH.md",
                "phases/01-addition/VERIFICATION.md", "phases/02-multiplication/VERIFICATION.md"):
        assert (ws / ".project" / rel).is_file(), rel
    assert "hijacked" not in (ws / ".project" / "ROADMAP.md").read_text(encoding="utf-8")
    assert "Status: completed" in (ws / ".project" / "STATE.md").read_text(encoding="utf-8")

    # The developer saw the phase brief, the roadmap, and in phase 2 the structural repo map.
    ctx1, ctx2 = (c["messages"][0]["content"] for c in dev.calls)
    assert "Phase 01-addition" in ctx1 and "<- CURRENT" in ctx1 and "reserved" not in ctx1
    assert "STRUCTURAL CONTEXT (repomap)" in ctx2 and "add()" in ctx2
    # The reviewer of phase 2 only saw phase 2's diff.
    review2 = rev.calls[1]["messages"][0]["content"]
    assert "test_mul.py" in review2 and "+def test_add" not in review2 and "Phase 02-multiplication" in review2

    log = subprocess.run(["git", "-C", str(ws), "log", "--format=%s"], capture_output=True, text=True).stdout
    assert "ai-lab: complete phase 01-addition" in log and "ai-lab: complete phase 02-multiplication" in log


@needs_git
def test_plan_then_run_uses_edited_roadmap(settings):
    orch = Orchestrator(settings, planner=PlannerAgent(ScriptedLLM([PLAN])), out=quiet)
    planned = asyncio.run(orch.plan("Create a calculator"))
    assert planned.status == "planned"
    roadmap_file = settings.workspace / ".project" / "roadmap.json"
    data = json.loads(roadmap_file.read_text(encoding="utf-8"))
    data["phases"] = data["phases"][:1]  # the user trims the plan by hand
    roadmap_file.write_text(json.dumps(data), encoding="utf-8")

    runner = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([PHASE1])),
                          reviewer=ReviewerAgent(ScriptedLLM([APPROVE])), out=quiet)
    state = asyncio.run(runner.run())
    assert state.status == "completed" and state.run_id == planned.run_id
    assert len(state.roadmap["phases"]) == 1


@needs_git
def test_phase_retry_limit_then_resume_keeps_feedback(settings):
    settings.max_iterations = 10
    settings.max_phase_retries = 0  # one iteration per phase
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([PHASE1])),
                        reviewer=ReviewerAgent(ScriptedLLM([REJECT])), out=quiet)
    state = asyncio.run(orch.run("calculator", use_planner=False))
    assert state.status == "failed" and "MAX_PHASE_RETRIES" in state.stop_reason
    assert state.roadmap["phases"][0]["status"] == "failed"

    fix = ScriptedLLM([PHASE1])
    resumed = asyncio.run(Orchestrator(settings, developer=DeveloperAgent(fix),
                                       reviewer=ReviewerAgent(ScriptedLLM([APPROVE])), out=quiet).resume())
    assert resumed.status == "completed"
    assert "needs work" in fix.calls[0]["messages"][0]["content"]  # reviewer feedback survived the resume


def test_missing_planner_falls_back_to_single_phase(lab_home):
    settings = load_settings(lab_home, mode="dry-run")
    lines = []
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([PHASE1])), out=lines.append)
    state = asyncio.run(orch.run("calculator"))
    assert state.status == "dry-run"
    assert any("no planner configured" in line for line in lines)
    assert not (settings.workspace / ".project").exists()


# ----------------------------------------------------------------- guards
def test_developer_cannot_touch_reserved_dirs(tmp_path):
    ws = Workspace(tmp_path)
    for rel in (".project/STATE.md", "graphify-out/graph.json"):
        with pytest.raises(SandboxError):
            ws.write_file(rel, "x")
        with pytest.raises(SandboxError):
            ws.delete_file(rel)
    ProjectArtifacts(ws).write_state(Roadmap.single_phase("g"), "run_x", "planned", None, 0)
    assert (tmp_path / ".project" / "STATE.md").is_file()


# -------------------------------------------------------------- knowledge
def test_repomap_ranks_relevant_files(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("billing/invoice.py", "import decimal\n\nclass InvoiceService:\n    def total(self):\n        pass\n")
    ws.write_file("users/auth.py", "def login(user):\n    pass\n")
    ws.write_file("web/app.ts", "import { x } from './y'\nexport function renderInvoice() {}\n")
    result = RepoMap(ws).query("fix invoice total calculation")
    assert result.files[0] == "billing/invoice.py"
    assert "class InvoiceService[total]" in result.text and "renderInvoice" in result.text


def test_knowledge_falls_back_without_graphify(lab_home, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    settings = load_settings(lab_home, overrides={"GRAPHIFY_ENABLED": "true"})
    assert isinstance(create_knowledge(settings, Workspace(lab_home / "ws")), RepoMap)
    strict = load_settings(lab_home, overrides={"GRAPHIFY_ENABLED": "true", "GRAPHIFY_REQUIRED": "true"})
    with pytest.raises(Exception, match="GRAPHIFY_REQUIRED"):
        create_knowledge(strict, Workspace(lab_home / "ws"))


@pytest.mark.skipif(shutil.which("graphify") is None, reason="graphify not installed")
def test_graphify_integration(tmp_path):
    from ai_lab.integrations.graphify import GraphifyKnowledge
    ws = Workspace(tmp_path)
    ws.write_file("slug.py", "def slugify(text):\n    return text.lower()\n")
    graph = GraphifyKnowledge(ws)
    graph.refresh()
    result = graph.query("slugify lowercase", 300)
    assert "slug.py" in result.files and result.source == "graphify"


# -------------------------------------------------------------------- RTK
def test_rtk_disabled_or_missing_is_a_noop(monkeypatch):
    assert RtkOptimizer(enabled=False).wrap(["git", "status"]) is None
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    assert not RtkOptimizer(enabled=True).enabled
    with pytest.raises(Exception, match="RTK_REQUIRED"):
        RtkOptimizer(enabled=True, required=True)


def test_rtk_rewrite_must_preserve_arguments(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, path=None: "/bin/rtk")
    rtk = RtkOptimizer()
    replies = {}

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 3, replies[args[2]], "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    replies.update({
        "python -m pytest -q": "rtk pytest -q",
        "git status": "rtk git status",
        "npm test": "",
        "pytest -q": "rtk pytest -q --deselect everything",  # adds arguments: rejected
        "git diff": "rtk run rm -rf /",                         # not a pure filter: rejected
        "cargo test": "rtk git log",                            # wraps a different tool: rejected
    })
    assert rtk.wrap(["python", "-m", "pytest", "-q"]) == ["/bin/rtk", "pytest", "-q"]
    assert rtk.wrap(["git", "status"]) == ["/bin/rtk", "git", "status"]
    for argv in (["npm", "test"], ["pytest", "-q"], ["git", "diff"], ["cargo", "test"]):
        assert rtk.wrap(argv) is None, argv


def test_rtk_failure_lines_are_detected():
    assert is_rtk_output_failure_line("1. [FAIL] test_bad")
    assert not is_rtk_output_failure_line("Pytest: 1 passed")


@pytest.mark.skipif(shutil.which("rtk") is None, reason="rtk not installed")
def test_rtk_real_pytest_run_keeps_exit_code_and_failures(tmp_path, monkeypatch):
    from ai_lab.execution import CommandPolicy, Sandbox, TerminalExecutor
    from ai_lab.validation import TestRunner
    # `rtk pytest` launches the PATH `python`, not sys.executable: put the interpreter running
    # the tests first so the result does not depend on whether the venv is activated.
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
    ws = Workspace(tmp_path)
    ws.write_file("test_x.py", "def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n")
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root), Sandbox(), mode="autonomous", rtk=RtkOptimizer())
    report = TestRunner(ws, terminal).run()
    assert report.passed is False and any("test_bad" in f for f in report.failures)
