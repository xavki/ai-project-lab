"""H3: `met` normalization. Unknown values are undetermined (UNAVAILABLE), never a silent false nor a true."""

import json

import pytest

from ai_lab.agents import parse_review
from ai_lab.agents.reviewer import normalize_met
from ai_lab.evaluation import EvaluationEngine, EvaluationInput, Status
from ai_lab.orchestrator.evaluator import evaluate
from ai_lab.validation import TestReport


@pytest.mark.parametrize(("raw", "expected"), [
    (True, True), ("true", True), ("TRUE", True), ("yes", True), ("Yes", True), ("sí", True), ("Sí", True),
    ("si", True), (" SI ", True),
    (False, False), ("false", False), ("False", False), ("no", False), ("NO", False),
])
def test_known_values(raw, expected):
    assert normalize_met(raw) is expected


@pytest.mark.parametrize("raw", [None, "", "maybe", "quizás", "partially", "parcialmente", 1, 0, "1", [], {}])
def test_unknown_values_are_undetermined(raw):
    assert normalize_met(raw) is None


def _review(met):
    item = {"criterion": "C1", "evidence": "test_c1 in tests/test_x.py"}
    if met is not ...:
        item["met"] = met
    return parse_review(json.dumps({"approved": True, "issues": [], "criteria": [item]}))


def _requirements(review):
    return EvaluationEngine().evaluate(EvaluationInput(review=review.to_dict(), acceptance_criteria=["C1"])) \
        .check("requirements")


@pytest.mark.parametrize("met", ["sí", "yes", True])
def test_spanish_and_english_yes_pass_the_same_way(met):
    assert _requirements(_review(met)).status == Status.PASS


@pytest.mark.parametrize("met", ["no", "false", False])
def test_spanish_and_english_no_fail_the_same_way(met):
    review = _review(met)
    assert _requirements(review).status == Status.FAIL
    assert not evaluate(review, TestReport(passed=True)).approved  # legacy verdict: unmet criterion blocks


@pytest.mark.parametrize("met", ["quizás", "maybe", None, ...])  # ... = the key is missing
def test_unknown_or_missing_is_unavailable_never_pass_nor_silent_fail(met):
    review = _review(met)
    assert review.criteria[0]["met"] is None
    check = _requirements(review)
    assert check.status == Status.UNAVAILABLE and "not recognized" in check.detail + str(check.items)
    assert review.unmet_criteria == []  # not reported as "not met" either
