import asyncio

import pytest

from ai_lab.agents import (DeveloperAgent, ReviewerAgent, ReviewInput, parse_developer_output, parse_review)
from ai_lab.agents.reviewer import ReviewIssue, ReviewResult
from ai_lab.errors import AgentOutputError
from ai_lab.orchestrator.evaluator import evaluate
from ai_lab.validation import TestReport
from conftest import ScriptedLLM

DEV_REPLY = """SUMMARY: add calculator

<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>

<<<FILE: tests/test_calc.py
```python
from calc import add

def test_add():
    assert add(1, 2) == 3
```
FILE>>>

<<<DELETE: old.py>>>
<<<COMMAND: npm install express>>>
"""


def test_parse_developer_blocks():
    result = parse_developer_output(DEV_REPLY)
    assert result.summary == "add calculator"
    assert [f.path for f in result.files] == ["calc.py", "tests/test_calc.py"]
    assert result.files[0].content == "def add(a, b):\n    return a + b\n"
    assert result.files[1].content.startswith("from calc import add")  # fences stripped
    assert "```" not in result.files[1].content
    assert result.deletes == ["old.py"]
    assert result.commands == ["npm install express"]


def test_parse_developer_rejects_free_text():
    with pytest.raises(AgentOutputError):
        parse_developer_output("Sure! Here is how you could do it...")


def test_developer_retries_once_on_bad_format():
    llm = ScriptedLLM(["I think we should...", DEV_REPLY])
    result = asyncio.run(DeveloperAgent(llm, rules="## Coding\n- be nice").run("# GOAL\nx"))
    assert len(result.files) == 2 and result.provider == "fake"
    assert len(llm.calls) == 2 and "could not be processed" in llm.calls[1]["messages"][-1]["content"]
    assert "PROJECT RULES" in llm.calls[0]["system"]


def test_parse_review_normalizes():
    review = parse_review("""```json
{"approved": "false", "score": 8.6, "summary": "ok-ish",
 "issues": [{"severity": "BLOCKER", "category": "weird", "description": "d", "file": "a.py", "line": 3},
            {"severity": "low", "category": "style"}],
 "tests": {"passed": true, "failed": [], "missing": ["edge case"]}}
```""")
    assert review.approved is False and review.score == 9
    assert len(review.issues) == 1  # the issue without description is dropped
    # An unknown severity is never downgraded: it is kept as "invalid" with the value the model sent.
    assert review.issues[0].severity == "invalid" and review.issues[0].original_severity == "BLOCKER"
    assert review.issues[0].category == "maintainability"


def test_parse_review_requires_approved():
    with pytest.raises(AgentOutputError):
        parse_review('{"score": 10}')


def test_reviewer_agent_uses_json_mode():
    llm = ScriptedLLM(['{"approved": true, "score": 7, "summary": "good", "issues": []}'])
    result = asyncio.run(ReviewerAgent(llm).run(ReviewInput("goal", "diff", "passed", "", ["a.py"])))
    assert result.approved and llm.calls[0]["json_mode"] is True


# ---------------------------------------------------------------- evaluator
def _review(approved, issues=()):
    return ReviewResult(approved, 5, "", list(issues))


def test_evaluator_approved_is_primary_not_score():
    green = TestReport(passed=True)
    assert evaluate(_review(True), green).approved
    high_score_rejected = ReviewResult(False, 10, "", [])
    assert not evaluate(high_score_rejected, green).approved


def test_evaluator_blocks_critical_issue_and_red_tests():
    critical = ReviewIssue("critical", "bug", "data loss")
    assert not evaluate(_review(True, [critical]), TestReport(passed=True)).approved
    assert not evaluate(_review(True), TestReport(passed=False)).approved
    assert not evaluate(_review(True), TestReport(passed=None)).approved
    assert evaluate(_review(True), TestReport(passed=None), require_tests=False).approved
