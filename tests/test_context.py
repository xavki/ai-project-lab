"""B2/B3: CONTEXT_MODE (legacy default / hybrid), context metrics and context budget."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.config import load_settings
from ai_lab.errors import ConfigurationError
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.context import PRIORITY, fit_sections
from ai_lab.tools import MeteredLLM, ToolLoop

EXISTING = "def add(a, b):\n    return a + b\n" + "# padding line\n" * 200
DEV = """SUMMARY: add mul
<<<FILE: calc.py
def add(a, b):
    return a + b


def mul(a, b):
    return a * b
FILE>>>
<<<FILE: test_calc.py
from calc import add, mul

def test_ops():
    assert add(2, 3) == 5 and mul(2, 3) == 6
FILE>>>
"""
READ = '{"tool": "read_file", "arguments": {"path": "calc.py"}}'
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})


def _events(settings, action):
    lines = (settings.logs_dir / "agents.log").read_text(encoding="utf-8").splitlines()
    return [e for e in map(json.loads, lines) if e.get("action") == action]


def _orch(settings, dev_replies):
    settings.workspace.mkdir(parents=True, exist_ok=True)
    (settings.workspace / "calc.py").write_text(EXISTING, encoding="utf-8")
    return Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM(dev_replies)),
                        reviewer=ReviewerAgent(ScriptedLLM([APPROVE])), out=lambda _: None)


# ------------------------------------------------------------ defaults
def test_defaults_and_validation(lab_home):
    s = load_settings(lab_home)
    assert (s.context_mode, s.tool_calling_enabled) == ("legacy", False)
    assert (s.max_context_tokens, s.max_context_files, s.max_file_size, s.max_tool_calls) == (12000, 12, 20000, 8)
    with pytest.raises(ConfigurationError):
        load_settings(lab_home, overrides={"CONTEXT_MODE": "magic"})


@needs_git
def test_legacy_default_is_unchanged(settings):
    settings.security_review = "off"
    dev = ScriptedLLM([DEV])
    orch = _orch(settings, [])
    orch._developer = DeveloperAgent(dev)
    state = asyncio.run(orch.run("multiply", use_planner=False))
    assert state.status == "completed"
    assert isinstance(orch.developer.llm, MeteredLLM) and not isinstance(orch.developer.llm, ToolLoop)
    prompt, system = dev.calls[0]["messages"][0]["content"], dev.calls[0]["system"]
    assert "# RELEVANT FILE CONTENTS" in prompt and "padding line" in prompt  # legacy pushes file contents
    assert "Available tools" not in system and len(dev.calls) == 1
    usage = next(e for e in _events(settings, "context_usage") if e["agent"] == "developer")
    assert usage["result"] == "legacy" and usage["files_loaded"] >= 1 and usage["tool_calls"] == 0
    assert usage["estimated_context_tokens"] == round(usage["context_chars"] / 4)


# --------------------------------------------------------------- hybrid
@needs_git
def test_hybrid_small_context_and_tools(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={"CONTEXT_MODE": "hybrid",
                                                                    "SECURITY_REVIEW": "off", "MAX_ITERATIONS": "3"})
    dev = ScriptedLLM([READ, DEV])
    orch = _orch(settings, [])
    orch._developer = DeveloperAgent(dev)
    state = asyncio.run(orch.run("add a mul function", use_planner=False))
    assert state.status == "completed", state.stop_reason
    first_prompt = dev.calls[0]["messages"][0]["content"]
    assert "padding line" not in first_prompt and "contents NOT included" in first_prompt  # no pushed contents
    assert "calc.py" in first_prompt and "Available tools" in dev.calls[0]["system"]
    assert "return a + b" in dev.calls[1]["messages"][-1]["content"]  # fetched on demand
    assert state.iterations[0]["context"]["mode"] == "hybrid"
    usage = next(e for e in _events(settings, "context_usage") if e["agent"] == "developer")
    assert usage["result"] == "hybrid" and usage["tool_calls"] == 1 and usage["files_loaded"] == 1
    # Estimates are named as such; real provider counts (if any) live only under provider_tokens.
    assert "estimated_context_tokens" in usage and "tokens" not in usage and "context_tokens" not in usage
    assert any(e.get("tool") == "read_file" for e in _events(settings, "tool_call"))


@needs_git
def test_tool_calling_flag_alone_keeps_legacy_context_but_adds_tools(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={"TOOL_CALLING_ENABLED": "true",
                                                                    "SECURITY_REVIEW": "off"})
    dev = ScriptedLLM([DEV])
    orch = _orch(settings, [])
    orch._developer = DeveloperAgent(dev)
    asyncio.run(orch.run("mul", use_planner=False))
    assert "# RELEVANT FILE CONTENTS" in dev.calls[0]["messages"][0]["content"]
    assert "Available tools" in dev.calls[0]["system"]


def test_privileged_tool_authorization(lab_home):
    s = load_settings(lab_home, mode="autonomous", overrides={"TOOL_AUTO_APPROVE": "run_tests"})
    orch = Orchestrator(s, out=lambda _: None)

    class T:
        name = "run_tests"

    assert orch._authorize_tool(T(), {}) is True
    strict = Orchestrator(load_settings(lab_home, mode="autonomous"), out=lambda _: None)
    assert strict._authorize_tool(T(), {}) is False  # autonomous without allow-list: denied
    asked = []
    interactive = Orchestrator(load_settings(lab_home, mode="interactive"),
                               confirm=lambda q: asked.append(q) or True, out=lambda _: None)
    assert interactive._authorize_tool(T(), {}) is True and "run_tests" in asked[0]


# --------------------------------------------------------------- budget
def test_budget_trims_lowest_priority_first_and_records_it():
    sections = [("goal", "G" * 100), ("phase", "P" * 300), ("failures", "F" * 400), ("review", "R" * 400),
                ("relevant_files", "L" * 800), ("graph", "Q" * 800), ("documentation", "D" * 600)]
    result = fit_sections(sections, 2400)
    assert result.chars <= 2400 + 600  # the appended note is the only overflow and it is explicit
    assert result.trimmed[0].startswith("documentation") and result.trimmed[1].startswith("graph")
    assert "goal" in result.included and "phase" in result.included
    assert "CONTEXT NOTE" in result.text and "documentation" in result.text.split("CONTEXT NOTE")[1]


def test_budget_never_silent_and_protected_sections_last():
    fits = fit_sections([("goal", "g" * 50), ("graph", "q" * 50)], 10_000)
    assert fits.trimmed == [] and "CONTEXT NOTE" not in fits.text
    tiny = fit_sections([("goal", "g" * 3000), ("phase", "p" * 3000), ("graph", "q" * 3000)], 1000)
    assert any(t.startswith("graph") for t in tiny.trimmed)
    assert any("truncated" in t for t in tiny.trimmed)  # protected sections cut only as a last resort, recorded
    assert list(PRIORITY) == ["goal", "requirements", "phase", "failures", "review", "summary", "relevant_files",
                              "research", "graph", "rules", "documentation"]
    # O2 auxiliary sections sit between the existing ones without reordering them.
    assert PRIORITY["review"] < PRIORITY["summary"] < PRIORITY["relevant_files"] < PRIORITY["research"] \
        < PRIORITY["graph"]
