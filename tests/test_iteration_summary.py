"""H4: ITERATION_SUMMARY.md = deterministic state (source of truth) + model narrative (untrusted, can be wrong).
Reproduces the real validation case: the narrative said the bug and the security issue were still pending
after both had been resolved. Ollama faked."""

import copy
import json

import pytest
from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, ORIGINAL, TEST_FILE, _setup
from test_research import REWRITE, SUMMARY_ON, SUMMARY_REPLY, FakeOllama, _run

from ai_lab.capabilities.summary import (
    IterationFacts,
    deterministic_state,
    fallback_narrative,
    find_contradictions,
    render,
)
from ai_lab.errors import ProviderUnavailableError
from ai_lab.metrics import summary_metrics
from ai_lab.providers import ollama as ollama_module

FAILING = ("SUMMARY: broken\n<<<FILE: calc.py\n" + ORIGINAL.replace("return a + b", "return a - b") + "FILE>>>\n"
           + TEST_FILE)
SECRET = "sk-proj-Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh8Ii9"


def narrative(**over):
    data = {"schema_version": 2, "summary": "Fixed add() and the tests pass.", "what_changed": ["calc.py patched"],
            "problems_observed": [], "resolved": ["add() returned a - b"], "next_steps": ["move to the next phase"]}
    data.update(over)
    return json.dumps(data)


def approved_record():
    checks = [{"name": n, "status": s} for n, s in (("tests", "PASS"), ("lint", "SKIPPED"), ("typecheck", "SKIPPED"),
                                                    ("review", "PASS"), ("security", "PASS"), ("verification", "PASS"))]
    checks.append({"name": "requirements", "status": "PASS",
                   "items": [{"id": "phase-01-c01", "status": "PASS"}, {"id": "phase-01-c02", "status": "PASS"}]})
    return {"developer": {"summary": "fix add", "files": ["calc.py"], "provider": "gemini", "model": "g"},
            "tests": {"passed": True, "commands": ["pytest"], "failures": []},
            "review": {"approved": True, "score": 9, "summary": "ok", "issues": [], "provider": "claude", "model": "c"},
            "security": {"blocking": 0, "sources": [{"source": "static", "status": "PASS"}]},
            "evaluation": {"checks": checks}, "commit": "abc1234"}


def state(**over):
    return deterministic_state("01-calc", 3, approved_record(), "approved", [], "next phase: none")


# ---------------------------------------------------------------- unit
def test_1_deterministic_state_comes_from_the_record_only():
    s = state()
    assert s["iteration_id"] == "01-calc-iteration-03" and s["outcome"] == "approved"
    assert (s["tests"], s["review"], s["security"], s["requirements"]) == ("PASS", "APPROVED", "PASS", "PASS")
    assert s["git_commit"] == "abc1234" and s["criteria"] == [{"id": "phase-01-c01", "status": "PASS"},
                                                              {"id": "phase-01-c02", "status": "PASS"}]
    assert s["providers"] == {"developer": "gemini/g", "reviewer": "claude/c"} and s["open_issues"] == []


def test_2_a_consistent_narrative_is_kept():
    cleaned, contradictions = find_contradictions(state(), json.loads(narrative()))
    assert contradictions == [] and cleaned["resolved"] == ["add() returned a - b"]


def test_3_4_5_real_case_two_contradictions_state_unchanged():
    s = state()
    before = copy.deepcopy(s)
    wrong = json.loads(narrative(problems_observed=["The bug is still pending in remove_item",
                                                    "A security issue remains in the query builder"]))
    cleaned, contradictions = find_contradictions(s, wrong)
    assert s == before  # the deterministic state never changes
    assert [c["field"] for c in contradictions] == ["open_issues", "security"]
    assert all(c["type"] == "summary_contradiction" and c["iteration_id"] == "01-calc-iteration-03"
               for c in contradictions)
    assert cleaned["problems_observed"] == []  # contradicted claims are not propagated as facts
    text = render(s, cleaned, "narrative by test", contradictions)
    assert "tests: **PASS**" in text and "security: **PASS**" in text  # state rendered from the state
    assert "## Discarded narrative (contradicted the deterministic state)" in text


@pytest.mark.parametrize(("field", "sentence"), [
    ("tests", "Tests are still failing on add()"),
    ("review", "The review rejected the change"),
    ("phase", "The phase is not complete yet"),
])
def test_other_contradictions_are_detected(field, sentence):
    _, contradictions = find_contradictions(state(), json.loads(narrative(summary=sentence)))
    assert [c["field"] for c in contradictions] == [field]


def test_history_wording_is_not_a_contradiction():
    _, contradictions = find_contradictions(state(), json.loads(narrative(
        resolved=["the failing test was fixed", "the security issue in the query was resolved"])))
    assert contradictions == []


def test_fallback_narrative_follows_the_state():
    facts = IterationFacts("01-calc", 3, "o", developer_summary="fix add")
    n = fallback_narrative(state(), facts)
    assert n["resolved"] == ["phase approved"] and find_contradictions(state(), n)[1] == []


def test_14_metrics_from_the_existing_logs():
    events = [{"action": "iteration_summary", "summary_calls": 1, "summary_failures": 0, "summary_contradictions": 2,
               "summary_generation_latency": 4.0},
              {"action": "iteration_summary", "summary_calls": 1, "summary_failures": 1, "summary_contradictions": 0,
               "summary_generation_latency": 2.0}]
    assert summary_metrics(events) == {"summaries": 2, "summary_calls": 2, "summary_failures": 1,
                                       "summary_contradictions": 2, "summary_generation_latency": 3.0}


# --------------------------------------------------------- orchestrator
def _summary_file(lab_home):
    return lab_home / "workspace" / "project" / ".project" / "phases" / "01-implementation" / "ITERATION_SUMMARY.md"


@needs_git
def test_15_summary_disabled_writes_nothing(lab_home):
    _run(_setup(lab_home, {"SECURITY_REVIEW": "off"}), [REWRITE])
    assert not _summary_file(lab_home).exists()


@needs_git
def test_summary_has_both_layers_and_feeds_the_next_developer(lab_home, monkeypatch):
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(summary=SUMMARY_REPLY))
    state_, dev = _run(_setup(lab_home, SUMMARY_ON), [FAILING, REWRITE])
    text = _summary_file(lab_home).read_text(encoding="utf-8")
    assert "## Deterministic state" in text and "## Narrative (narrative by ollama/m" in text
    assert "01-implementation-iteration-02" in text
    second = dev.calls[1]["messages"][0]["content"]
    assert "# PREVIOUS ITERATION SUMMARY" in second and 'capability="summarization" trusted="false"' in second
    first = state_.iterations[0]["summary"]
    assert first["schema_version"] == 2 and first["deterministic_state"]["outcome"] == "tests_blocked"
    assert first["deterministic_state"]["tests"] == "FAIL"


@needs_git
def test_6_7_8_9_wrong_narrative_changes_nothing_and_iterations_stay_isolated(lab_home, monkeypatch):
    lies = narrative(summary="Tests are still failing and the phase is not complete.",
                     problems_observed=["The bug is still pending", "A security issue remains"])
    fake = FakeOllama(summary=lies)
    monkeypatch.setattr(ollama_module, "request_json", fake)
    reject = json.dumps({"approved": False, "score": 4, "summary": "needs one more pass", "issues": []})
    settings = _setup(lab_home, {**SUMMARY_ON, "SECURITY_REVIEW": "phase"})
    import asyncio

    from ai_lab.agents import DeveloperAgent, ReviewerAgent
    from ai_lab.orchestrator import Orchestrator
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([FAILING, REWRITE, REWRITE])),
                        reviewer=ReviewerAgent(ScriptedLLM([reject, APPROVE])), out=lambda _: None)
    st = asyncio.run(orch.run("tidy calc", use_planner=False))
    assert st.status == "completed"  # 7. the phase is completed regardless of the narrative
    last = st.iterations[-1]
    assert last["tests"]["passed"] is True  # 9. tests unchanged
    assert last["security"]["blocking"] == 0  # 8. security unchanged
    det = last["summary"]["deterministic_state"]
    assert (det["outcome"], det["tests"], det["security"]) == ("approved", "PASS", "PASS")
    fields = sorted(c["field"] for c in last["summary"]["contradictions"])
    assert fields == ["open_issues", "security", "tests"]  # at most one contradiction per sentence
    # 6. iteration 3 was summarized from its own snapshot only: no output of iteration 1's failing test
    summary_calls = [p for p in fake.sent if "Summary worker" in p["messages"][0]["content"]]
    third = summary_calls[2]["messages"][1]["content"]
    assert "01-implementation-iteration-03" in third and "01-implementation-iteration-01" not in third
    assert "passed=False" in summary_calls[0]["messages"][1]["content"] and "passed=False" not in third
    assert "PREVIOUS ITERATION SUMMARY" not in third and "## Deterministic state" not in third  # no old summaries
    events = "".join(p.read_text(encoding="utf-8") for p in settings.logs_dir.rglob("*.log"))
    assert events.count('"action": "summary_contradiction"') >= 4  # 4. recorded with the existing logs


@needs_git
def test_10_secrets_never_reach_the_summary_the_model_or_the_logs(lab_home, monkeypatch):
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(summary=narrative(summary=f"key {SECRET}")))
    leaky = FAILING.replace("# filler\n", f"API_KEY = '{SECRET}'\n", 1)
    st, _ = _run(_setup(lab_home, SUMMARY_ON), [leaky, REWRITE])
    settings_logs = lab_home / "logs"
    assert SECRET not in _summary_file(lab_home).read_text(encoding="utf-8")
    assert SECRET not in json.dumps(ollama_module.request_json.sent)
    assert SECRET not in json.dumps([it.get("summary") for it in st.iterations])
    assert all(SECRET not in p.read_text(encoding="utf-8") for p in settings_logs.rglob("*.log"))


@pytest.mark.parametrize("fake", [
    FakeOllama(error=ProviderUnavailableError("ollama: cannot reach", "ollama")),   # 11. unavailable
    FakeOllama(summary=json.dumps({"schema_version": 2, "summary": "only this"})),   # 12. incomplete schema
    FakeOllama(summary=narrative(schema_version=1)),                                 # 13. old / unknown version
    FakeOllama(summary=narrative(schema_version=7)),
])
@needs_git
def test_11_12_13_degradation_keeps_the_state_and_a_deterministic_narrative(lab_home, monkeypatch, fake):
    monkeypatch.setattr(ollama_module, "request_json", fake)
    st, _ = _run(_setup(lab_home, SUMMARY_ON), [FAILING, REWRITE])
    text = _summary_file(lab_home).read_text(encoding="utf-8")
    assert "## Deterministic state" in text and "deterministic narrative; model unavailable" in text
    info = st.iterations[0]["summary"]
    assert info["source"] == "deterministic" and info["deterministic_state"]["tests"] == "FAIL"
    assert st.status == "completed"
