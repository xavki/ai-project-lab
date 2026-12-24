"""H8.3: security is independent of the review. The 9 explicit Reviewer x Security combinations, and the
closing rule: a phase closes only when review is PASS **and** security is PASS.

Reviewer:  PASS (approves) | FAIL (rejects) | UNAVAILABLE (every provider of the reviewer fails)
Security:  PASS (no blocking finding, every required source ran)
           FAIL (a real static finding: shell=True)
           UNAVAILABLE (the AI security agent, a required source, cannot run; SECURITY_REQUIRED=false)

Before H8 the security gate only ran when the verdict was approved (found by the H7 benchmark)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git
from test_phase3 import APPROVE, INSECURE
from test_phase3 import SECURE as SECURE_CODE

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.agents.security import SecurityAgent
from ai_lab.errors import ProviderUnavailableError
from ai_lab.orchestrator import Orchestrator

REJECT = json.dumps({"approved": False, "score": 3, "summary": "rename run() to execute()", "issues": [
    {"severity": "low", "category": "style", "file": "runner.py", "line": 4, "description": "naming"}]})
NO_FINDINGS = json.dumps({"summary": "nothing", "findings": []})
SECURE = SECURE_CODE + INSECURE[INSECURE.index("<<<FILE: test_runner.py"):]  # same tests, no shell=True


class Down:
    """A model whose every provider is unavailable."""

    def __init__(self):
        self.calls = 0

    async def generate(self, messages, system=None, json_mode=False):
        self.calls += 1
        raise ProviderUnavailableError("every provider failed", "fake")


def reviewer_llm(kind):
    return {"PASS": lambda: ScriptedLLM([APPROVE]), "FAIL": lambda: ScriptedLLM([REJECT]), "UNAVAILABLE": Down}[kind]()


def one_iteration(settings, reviewer, security):
    """A single iteration (no retries), so the closing decision of that iteration is what is observed."""
    settings.max_iterations, settings.max_phase_retries = 1, 0
    code = INSECURE if security == "FAIL" else SECURE
    sec = Down() if security == "UNAVAILABLE" else ScriptedLLM([NO_FINDINGS])
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([code])),
                        reviewer=ReviewerAgent(reviewer_llm(reviewer)), security=SecurityAgent(sec), out=lambda _: None)
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    return state, state.iterations[0], sec


def check(record, name):
    return next(c for c in record["evaluation"]["checks"] if c["name"] == name)


def phase_closed(state):
    return state.status == "completed" and state.roadmap["phases"][0]["status"] == "completed"


MATRIX = [(r, s) for r in ("PASS", "FAIL", "UNAVAILABLE") for s in ("PASS", "FAIL", "UNAVAILABLE")]


@pytest.mark.parametrize(("reviewer", "security"), MATRIX, ids=[f"review_{r}-security_{s}" for r, s in MATRIX])
@needs_git
def test_reviewer_x_security(settings, reviewer, security):
    state, record, sec = one_iteration(settings, reviewer, security)
    # security always runs and is evaluated, whatever the review said (AI agent included)
    assert record["security"]["status"] == security
    assert check(record, "security")["status"] == security
    assert sec.calls == 1 if security == "UNAVAILABLE" else len(sec.calls) == 1
    # the review signal is what the reviewer gave, never invented
    assert check(record, "review")["status"] == reviewer
    assert ("review" in record) == (reviewer != "UNAVAILABLE")
    # the phase closes only with review PASS and security PASS
    assert phase_closed(state) == (reviewer == "PASS" and security == "PASS")
    assert record["verdict"]["approved"] == (reviewer == "PASS" and security == "PASS")
    if reviewer == "UNAVAILABLE":  # every reviewer provider failed: recorded, then fail fast
        assert state.status == "error" and record["review_unavailable"]["kind"] == "provider unavailable"


# ------------------------------------------------------- explicit properties
@pytest.mark.parametrize("reviewer", ["PASS", "FAIL", "UNAVAILABLE"])
@needs_git
def test_security_unavailable_is_never_pass(settings, reviewer):
    state, record, _ = one_iteration(settings, reviewer, "UNAVAILABLE")
    assert check(record, "security")["status"] == "UNAVAILABLE" and not phase_closed(state)
    assert any("security unavailable: ai" in r for r in record["verdict"]["reasons"])


@pytest.mark.parametrize("reviewer", ["PASS", "FAIL", "UNAVAILABLE"])
@needs_git
def test_security_fail_is_never_pass(settings, reviewer):
    state, record, _ = one_iteration(settings, reviewer, "FAIL")
    assert check(record, "security")["status"] == "FAIL" and not phase_closed(state)


@needs_git
def test_a_real_static_finding_reaches_evaluation_with_a_failing_reviewer(settings):
    _, record, _ = one_iteration(settings, "FAIL", "FAIL")
    static = next(s for s in record["security"]["sources"] if s["source"] == "static")
    assert static["status"] == "FAIL"
    assert any(f["rule"] == "py-shell-true" and f["file"] == "runner.py" for f in record["security"]["findings"])
    assert {i["source"] for i in check(record, "security")["items"]} >= {"static", "secrets", "ai"}
    assert any("shell=True" in r or "subprocess" in r for r in record["verdict"]["reasons"])


@needs_git
def test_a_failing_reviewer_does_not_erase_a_security_pass(settings):
    _, record, sec = one_iteration(settings, "FAIL", "PASS")
    assert check(record, "review")["status"] == "FAIL" and check(record, "security")["status"] == "PASS"
    assert len(sec.calls) == 1  # the AI security review ran too


@needs_git
def test_an_unavailable_reviewer_does_not_stop_security(settings):
    state, record, sec = one_iteration(settings, "UNAVAILABLE", "FAIL")
    assert state.status == "error" and len(sec.calls) == 1
    assert record["security"]["blocking"] >= 1 and check(record, "security")["status"] == "FAIL"
    assert check(record, "review")["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("reviewer", ["FAIL", "UNAVAILABLE"])
@needs_git
def test_the_phase_cannot_close_without_review_pass(settings, reviewer):
    state, record, _ = one_iteration(settings, reviewer, "PASS")
    assert check(record, "security")["status"] == "PASS" and not phase_closed(state)


@pytest.mark.parametrize("security", ["FAIL", "UNAVAILABLE"])
@needs_git
def test_the_phase_cannot_close_without_security_pass(settings, security):
    state, record, _ = one_iteration(settings, "PASS", security)
    assert check(record, "review")["status"] == "PASS" and not phase_closed(state)


@needs_git
def test_closing_requires_both_signals_pass(settings):
    state, record, _ = one_iteration(settings, "PASS", "PASS")
    assert (check(record, "review")["status"], check(record, "security")["status"]) == ("PASS", "PASS")
    assert phase_closed(state)


# ------------------------------------------------------------ configuration
@needs_git
def test_security_required_aborts_when_the_ai_agent_is_unavailable(settings):
    settings.security_required = True
    state, _, _ = one_iteration(settings, "PASS", "UNAVAILABLE")
    assert state.status == "error"


@needs_git
def test_a_fixed_finding_lets_the_phase_close_in_the_next_iteration(settings):
    sec = ScriptedLLM([NO_FINDINGS, NO_FINDINGS])
    dev = ScriptedLLM([INSECURE, SECURE])
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM([REJECT, APPROVE])),
                        security=SecurityAgent(sec), out=lambda _: None)
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    assert "shell=True" in dev.calls[1]["messages"][0]["content"]  # the finding reached the Developer
    assert phase_closed(state) and len(sec.calls) == 2
