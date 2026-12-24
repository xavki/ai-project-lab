"""A2: EvaluationEngine (PASS / FAIL / SKIPPED / UNAVAILABLE per check)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.config import load_settings
from ai_lab.errors import ConfigurationError
from ai_lab.evaluation import (
    EvaluationEngine,
    EvaluationInput,
    EvaluationPolicy,
    Status,
)
from ai_lab.orchestrator import Orchestrator

CRITERIA = ["add(2, 3) == 5"]
REVIEW_OK = {"approved": True, "score": 6, "summary": "fine", "issues": [],
             "criteria": [{"criterion": "add(2, 3) == 5", "met": True, "evidence": "test_add in test_calc.py"}]}
TESTS_OK = {"passed": True, "commands": ["pytest"], "failures": [], "checks": []}
TESTS_FAIL = {"passed": False, "commands": ["pytest"], "failures": ["FAILED test_x"], "checks": []}
SEC_OK = {"findings": [], "sources": [{"source": "static", "status": "PASS"}]}


def run(**kw):
    base = {"tests": TESTS_OK, "review": REVIEW_OK, "acceptance_criteria": CRITERIA, "security": SEC_OK,
            "commit": "abc12345", "phase_changed_files": 2}
    base.update(kw)
    return EvaluationEngine().evaluate(EvaluationInput(**base))


# -------------------------------------------------- mandatory scenarios
def test_reviewer_approved_but_tests_fail_is_fail():
    report = run(tests=TESTS_FAIL)
    assert report.status == Status.FAIL and report.check("tests").status == Status.FAIL
    assert report.check("review").status == Status.PASS
    assert any(r.startswith("tests:") for r in report.reasons)


def test_all_blocking_checks_pass_is_pass():
    report = run()
    assert report.passed and report.status == Status.PASS
    for name in ("review", "tests", "security", "requirements"):
        assert report.check(name).status == Status.PASS


def test_lint_skipped_is_not_pass():
    report = run()
    lint = report.check("lint")
    assert lint.status == Status.SKIPPED and lint.status != Status.PASS
    assert "no lint tool" in lint.detail
    assert report.check("typecheck").status == Status.SKIPPED


# ------------------------------------------------------- every state
def test_requirements_states():
    assert run(acceptance_criteria=[]).check("requirements").status == Status.SKIPPED
    no_evidence = dict(REVIEW_OK, criteria=[{"criterion": CRITERIA[0], "met": True, "evidence": ""}])
    assert run(review=no_evidence).check("requirements").status == Status.UNAVAILABLE
    not_assessed = dict(REVIEW_OK, criteria=[])
    assert run(review=not_assessed).check("requirements").status == Status.UNAVAILABLE
    unmet = dict(REVIEW_OK, criteria=[{"criterion": CRITERIA[0], "met": False, "evidence": "x"}])
    report = run(review=unmet)
    assert report.check("requirements").status == Status.FAIL and not report.passed


def test_tests_states():
    assert run(tests={"passed": None, "commands": [], "failures": []}).check("tests").status == Status.SKIPPED
    denied = {"passed": False, "commands": ["npm test"], "failures": ["npm test: could not run: denied"]}
    assert run(tests=denied).check("tests").status == Status.UNAVAILABLE
    assert run(tests=None).check("tests").status == Status.UNAVAILABLE


def test_lint_and_typecheck_states():
    checks = [{"name": "lint:ruff", "passed": True}, {"name": "typecheck:mypy", "passed": False}]
    report = run(tests=dict(TESTS_OK, checks=checks))
    assert report.check("lint").status == Status.PASS and report.check("typecheck").status == Status.FAIL
    assert report.passed  # advisory by default
    broken = dict(TESTS_OK, checks=[{"name": "lint:ruff", "passed": None}])
    assert run(tests=broken).check("lint").status == Status.UNAVAILABLE


def test_review_states():
    assert run(review=None).check("review").status == Status.SKIPPED
    assert run(review=dict(REVIEW_OK, approved=False)).check("review").status == Status.FAIL
    critical = dict(REVIEW_OK, issues=[{"severity": "critical", "category": "bug", "description": "x"}])
    assert run(review=critical).check("review").status == Status.FAIL


def test_security_states():
    assert EvaluationEngine().evaluate(EvaluationInput(security_enabled=False)).check("security").status == Status.SKIPPED
    blocking = {"findings": [{"severity": "high", "evidence": "os.system(x)"}]}
    assert run(security=blocking).check("security").status == Status.FAIL
    unproven = {"findings": [{"severity": "critical", "evidence": "", "verified": False}]}
    assert run(security=unproven).check("security").status == Status.PASS
    nothing_ran = {"findings": [], "sources": [{"source": "static", "status": "UNAVAILABLE"}]}
    assert run(security=nothing_ran).check("security").status == Status.UNAVAILABLE


def test_git_and_verification_states():
    assert run(commit=None).check("git").status == Status.SKIPPED
    assert run(git_available=False).check("git").status == Status.UNAVAILABLE
    assert run(auto_commit_mode="disabled").check("git").status == Status.SKIPPED
    assert run(phase_changed_files=0).check("verification").status == Status.FAIL
    assert run(phase_changed_files=None).check("verification").status == Status.UNAVAILABLE
    assert run().check("verification").status == Status.PASS


def test_score_is_informative_only():
    low = run(review=dict(REVIEW_OK, score=1))
    high_rejected = run(review=dict(REVIEW_OK, score=10, approved=False))
    assert low.passed and low.score == 1 and not high_rejected.passed


# --------------------------------------------------------------- policy
def test_blocking_skipped_policy_is_configurable():
    no_tests = {"tests": {"passed": None, "commands": [], "failures": []}}
    strict = EvaluationEngine(EvaluationPolicy(allow_unverified=())).evaluate(EvaluationInput(
        review=REVIEW_OK, acceptance_criteria=CRITERIA, security=SEC_OK, commit="a", phase_changed_files=1, **no_tests))
    assert not strict.passed and any("tests is SKIPPED" in r for r in strict.reasons)
    lenient = EvaluationEngine(EvaluationPolicy(allow_unverified=("tests",))).evaluate(EvaluationInput(
        review=REVIEW_OK, acceptance_criteria=CRITERIA, security=SEC_OK, commit="a", phase_changed_files=1, **no_tests))
    assert lenient.passed and lenient.unverified_blocking == ["tests=SKIPPED"]


def test_policy_from_settings(lab_home):
    policy = EvaluationPolicy.from_settings(load_settings(lab_home))
    assert policy.blocking == ("requirements", "tests", "review", "security")
    custom = load_settings(lab_home, overrides={"EVAL_BLOCKING": "tests,review", "CHECKS_BLOCKING": "true",
                                                "REQUIRE_TESTS": "false"})
    p = EvaluationPolicy.from_settings(custom)
    assert p.blocking == ("tests", "review", "lint", "typecheck") and "tests" in p.allow_unverified
    with pytest.raises(ConfigurationError):
        EvaluationPolicy.from_settings(load_settings(lab_home, overrides={"EVAL_BLOCKING": "tests,magic"}))


# ------------------------------------------------- flag and persistence
DEV = """SUMMARY: add
<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(2, 3) == 5
FILE>>>
"""
# Approved, but the only criterion is "met" WITHOUT evidence -> requirements UNAVAILABLE.
REVIEW_NO_EVIDENCE = json.dumps({"approved": True, "score": 9, "summary": "ok", "issues": [],
                                 "criteria": [{"criterion": "The goal is fully implemented", "met": True,
                                               "evidence": ""}]})
REVIEW_WITH_EVIDENCE = json.dumps({"approved": True, "score": 9, "summary": "ok", "issues": [], "criteria": [
    {"criterion": "The goal is fully implemented", "met": True, "evidence": "calc.py add()"},
    {"criterion": "Automated tests cover the main behaviour and pass", "met": True, "evidence": "test_add"}]})


def _orch(settings, reviews):
    return Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([DEV, DEV])),
                        reviewer=ReviewerAgent(ScriptedLLM(reviews)), out=lambda _: None)


@needs_git
def test_flag_off_by_default_keeps_legacy_decision_and_records_shadow_report(settings):
    assert settings.evaluation_engine_enabled is False
    settings.security_review = "off"
    state = asyncio.run(_orch(settings, [REVIEW_NO_EVIDENCE]).run("calc", use_planner=False))
    assert state.status == "completed" and state.iteration == 1  # legacy approved, exactly as before
    evaluation = state.iterations[0]["evaluation"]
    assert evaluation["mode"] == "shadow" and evaluation["status"] == "PASS"  # requirements tolerated by default
    assert "requirements=UNAVAILABLE" in evaluation["unverified_blocking"]
    assert state.roadmap["phases"][0]["evaluation"]["status"] == "PASS"  # persisted in the phase state
    verification = (settings.workspace / ".project" / "phases" / "01-implementation" / "VERIFICATION.md")
    text = verification.read_text(encoding="utf-8")
    assert "## Evaluation engine: PASS (shadow" in text and "| requirements | UNAVAILABLE | yes |" in text


@needs_git
def test_flag_on_engine_decides(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={
        "EVALUATION_ENGINE_ENABLED": "true", "EVAL_ALLOW_UNVERIFIED": "", "SECURITY_REVIEW": "off",
        "MAX_ITERATIONS": "3"})
    state = asyncio.run(_orch(settings, [REVIEW_NO_EVIDENCE, REVIEW_WITH_EVIDENCE]).run("calc", use_planner=False))
    first, second = state.iterations
    assert first["evaluation"]["mode"] == "active" and first["evaluation"]["status"] == "FAIL"
    assert first["verdict"]["approved"] is True  # the legacy evaluator would have approved...
    assert state.status == "completed" and state.iteration == 2  # ...but the engine asked for evidence first
    assert second["evaluation"]["status"] == "PASS"


def test_unresolved_patch_blocks_even_when_reviewer_approves():
    from ai_lab.agents.reviewer import ReviewResult
    from ai_lab.orchestrator.evaluator import evaluate
    from ai_lab.validation import TestReport
    report = run(unresolved_patches=["calc.py"])
    assert not report.passed and report.check("verification").status == Status.FAIL
    assert any("unresolved patch" in r for r in report.reasons)
    assert run(unresolved_patches=[]).passed
    legacy = evaluate(ReviewResult(True, 9, "ok"), TestReport(passed=True), unresolved_patches=["calc.py"])
    assert not legacy.approved and "unresolved patch(es): calc.py" in legacy.reasons
