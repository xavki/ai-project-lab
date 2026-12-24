"""H2: one severity normalization (es/en, accents, case); unknown values are kept as "invalid", never downgraded."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent, parse_review
from ai_lab.agents.security import SecurityAgent, parse_security
from ai_lab.config import load_settings
from ai_lab.evaluation import (
    EvaluationEngine,
    EvaluationInput,
    EvaluationPolicy,
    Status,
)
from ai_lab.evaluation.engine import DEFAULT_ALLOW_UNVERIFIED
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.evaluator import evaluate
from ai_lab.security import blocking
from ai_lab.security.severity import (
    INVALID,
    MISSING,
    invalid_findings,
    normalize_severity,
)
from ai_lab.validation import TestReport

DIFF = "+++ b/runner.py\n+import subprocess\n+def run(cmd):\n+    return subprocess.run(cmd, shell=True)\n"


def _security_reply(severity):
    item = {"category": "injection", "file": "runner.py", "line": 3, "description": "shell injection",
            "evidence": "subprocess.run(cmd, shell=True)"}
    if severity is not None:
        item["severity"] = severity
    return json.dumps({"summary": "s", "findings": [item]})


@pytest.mark.parametrize(("raw", "expected"), [
    ("crítica", "critical"), ("critica", "critical"), ("CRÍTICO", "critical"), ("critico", "critical"),
    ("Critical", "critical"), ("alta", "high"), ("Alto", "high"), ("HIGH", "high"), ("media", "medium"),
    ("medio", "medium"), ("Medium", "medium"), ("baja", "low"), ("BAJO", "low"), ("low", "low"), (" high ", "high"),
])
def test_every_spanish_and_english_variant(raw, expected):
    assert normalize_severity(raw) == (expected, None)


@pytest.mark.parametrize("raw", ["BLOCKER", "severe", "moderada", "urgente", "5", "critical!!"])
def test_unknown_value_is_invalid_with_the_original_kept_verbatim(raw):
    assert normalize_severity(raw) == (INVALID, raw)


def test_missing_severity_is_invalid_not_medium():
    assert normalize_severity(None) == (INVALID, MISSING)
    assert normalize_severity("  ") == (INVALID, MISSING)
    [finding] = parse_security(_security_reply(None), DIFF).findings
    assert finding.severity == INVALID and finding.original_severity == MISSING


def test_a_spanish_critical_finding_still_blocks():
    findings = parse_security(_security_reply("crítica"), DIFF).findings
    assert findings[0].severity == "critical" and blocking(findings) == findings
    verdict = evaluate(parse_review(json.dumps({"approved": True, "issues": []})), TestReport(passed=True),
                       security_blocking=blocking(findings))
    assert not verdict.approved and any(r.startswith("security [critical]") for r in verdict.reasons)
    engine = EvaluationEngine().evaluate(EvaluationInput(security={"findings": [f.to_dict() for f in findings]}))
    assert engine.check("security").status == Status.FAIL


def test_unknown_severity_is_kept_and_security_never_passes():
    result = parse_security(_security_reply("urgentísimo"), DIFF)
    [finding] = result.findings  # kept, not dropped
    assert finding.severity == INVALID and finding.original_severity == "urgentísimo"
    assert not blocking(result.findings)  # not silently promoted either...
    check = EvaluationEngine().evaluate(EvaluationInput(security={"findings": [finding.to_dict()]})).check("security")
    assert check.status == Status.UNAVAILABLE and "urgentísimo" in check.detail  # ...and never PASS
    # A real critical finding next to it still makes the check FAIL (FAIL wins over UNAVAILABLE).
    critical = parse_security(_security_reply("critical"), DIFF).findings[0]
    both = {"findings": [finding.to_dict(), critical.to_dict()]}
    assert EvaluationEngine().evaluate(EvaluationInput(security=both)).check("security").status == Status.FAIL


def test_security_is_not_in_the_default_allow_unverified(lab_home):
    assert "security" not in DEFAULT_ALLOW_UNVERIFIED
    policy = EvaluationPolicy.from_settings(load_settings(lab_home, mode="autonomous"))
    assert policy.allow_unverified == ("requirements",) and "security" in policy.blocking


def test_invalid_security_blocks_unless_security_is_explicitly_allowed():
    [finding] = parse_security(_security_reply("xyz"), DIFF).findings
    review, tests = parse_review(json.dumps({"approved": True, "issues": []})), TestReport(passed=True)
    blocked = evaluate(review, tests, security_invalid=[finding], allow_unverified=("requirements",))
    assert not blocked.approved and any("unrecognized severity" in r and "'xyz'" in r for r in blocked.reasons)
    allowed = evaluate(review, tests, security_invalid=[finding], allow_unverified=("requirements", "security"))
    assert allowed.approved
    # Engine: blocks by default; with the explicit policy the phase may continue, listed as unverified, never PASS.
    data = EvaluationInput(tests={"passed": True}, review={"approved": True, "issues": []},
                           security={"findings": [finding.to_dict()]}, phase_changed_files=1, commit="abc")
    default = EvaluationEngine().evaluate(data)
    assert not default.passed and any(r.startswith("security is UNAVAILABLE") for r in default.reasons)
    policy = EvaluationPolicy(allow_unverified=("requirements", "security"))
    tolerated = EvaluationEngine(policy).evaluate(data)
    assert tolerated.passed and "security=UNAVAILABLE" in tolerated.unverified_blocking
    assert tolerated.check("security").status == Status.UNAVAILABLE


def test_review_issue_with_unknown_severity_is_never_a_silent_pass():
    review = parse_review(json.dumps({"approved": True, "issues": [
        {"severity": "gravísima", "category": "bug", "description": "loses data"}]}))
    [issue] = review.issues
    assert issue.severity == INVALID and issue.original_severity == "gravísima"
    assert not evaluate(review, TestReport(passed=True)).approved
    engine = EvaluationEngine().evaluate(EvaluationInput(review=review.to_dict()))
    assert engine.check("review").status == Status.UNAVAILABLE
    alta = parse_review(json.dumps({"approved": True, "issues": [
        {"severity": "Crítica", "category": "bug", "description": "loses data"}]}))
    assert alta.issues[0].severity == "critical" and not evaluate(alta, TestReport(passed=True)).approved


# No static-scanner hit: the security agent's finding is the only thing that can block.
RUNNER = """SUMMARY: runner
<<<FILE: runner.py
import subprocess


def run(cmd):
    return subprocess.run(cmd, check=False)
FILE>>>
<<<FILE: test_runner.py
from runner import run

def test_run_exists():
    assert callable(run)
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "fine", "issues": [],
                      "criteria": [{"criterion": "The goal is fully implemented", "met": True, "evidence": "runner.py"}]})
CLEAN = json.dumps({"summary": "fine", "findings": []})


def _agent_reply(severity):
    return _security_reply(severity).replace("subprocess.run(cmd, shell=True)", "subprocess.run(cmd, check=False)")


def _orchestrate(lab_home, security_replies, extra=None):
    settings = load_settings(lab_home, mode="autonomous", overrides={"MAX_ITERATIONS": "3", **(extra or {})})
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([RUNNER, RUNNER])),
                        reviewer=ReviewerAgent(ScriptedLLM([APPROVE, APPROVE])),
                        security=SecurityAgent(ScriptedLLM(security_replies)), out=lambda _: None)
    return asyncio.run(orch.run("Command runner", use_planner=False)), settings


@needs_git
def test_run_with_an_invalid_security_finding_is_blocked_then_shown(lab_home):
    state, _ = _orchestrate(lab_home, [_agent_reply("xyz"), CLEAN])
    first = state.iterations[0]
    assert first["security"]["invalid"] == 1 and not first["verdict"]["approved"]
    assert first["evaluation"]["checks"][5]["status"] == "UNAVAILABLE"  # security check, shadow report
    assert any("ai" == s["source"] and s["status"] == "UNAVAILABLE" for s in first["security"]["sources"])
    assert state.status == "completed" and state.iteration == 2  # continues once the finding is resolved


@needs_git
def test_explicit_policy_lets_the_phase_continue_and_the_report_says_so(lab_home):
    state, settings = _orchestrate(lab_home, [_agent_reply("xyz")],
                                   {"EVAL_ALLOW_UNVERIFIED": "requirements,security"})
    assert state.status == "completed" and state.iteration == 1
    verification = (settings.workspace / ".project" / "phases" / "01-implementation" / "VERIFICATION.md")
    text = verification.read_text(encoding="utf-8")
    assert "invalid (model said 'xyz')" in text and "NOT verified" in text
    accepted = next(line for line in text.splitlines() if line.startswith("Blocking checks accepted without verification"))
    assert "security=UNAVAILABLE" in accepted
    assert invalid_findings(state.iterations[0]["security"]["findings"])
