"""H2: explicit, conservative Ollama context budget; never a silently truncated prompt. Ollama faked."""

import asyncio
import json

import pytest

from ai_lab.capabilities import Capability, WorkerSchema
from ai_lab.capabilities.base import (
    NOTE_RESERVE,
    OllamaBudget,
    ollama_budget,
    possible_truncation,
)
from ai_lab.config import load_settings
from ai_lab.metrics import capability_metrics
from ai_lab.providers import ollama as ollama_module

SCHEMA = WorkerSchema("probe", {"summary": str})
GOOD = json.dumps({"schema_version": 1, "summary": "ok"})
SYSTEM = "You are a probe."
ON = {"OLLAMA_RESEARCH_ENABLED": "true", "RESEARCH_PROVIDER": "ollama", "RESEARCH_MODEL": "m",
      "OLLAMA_NUM_CTX": "8192"}


class Log:
    def __init__(self):
        self.events = []

    def event(self, category, action, **fields):
        self.events.append({"action": action, **fields})


class FakeOllama:
    """The real OllamaProvider with its HTTP call replaced; returns documented Ollama metadata."""

    def __init__(self, done_reason="stop", prompt_eval_count=100, eval_count=20, reply=GOOD):
        self.done_reason, self.prompt_eval_count, self.eval_count, self.reply = (done_reason, prompt_eval_count,
                                                                                 eval_count, reply)
        self.sent = []

    def __call__(self, method, url, provider, payload=None, headers=None, timeout=300):
        self.sent.append(payload)
        data = {"message": {"content": self.reply}, "done": True}
        for key in ("done_reason", "prompt_eval_count", "eval_count"):
            if getattr(self, key) is not None:
                data[key] = getattr(self, key)
        return data


@pytest.fixture
def fake(monkeypatch):
    f = FakeOllama()
    monkeypatch.setattr(ollama_module, "request_json", f)
    return f


def cap(lab_home, log=None, **over):
    return Capability("research", load_settings(lab_home, overrides={**ON, **over}), log)


def run(c, sections):
    return asyncio.run(c.run(SYSTEM, sections, SCHEMA))


def sent_chars(payload):
    return sum(len(m["content"]) for m in payload["messages"])


def fit_budget(c):
    """Characters the Context Budget may use for the sections (the note reserve is kept apart)."""
    return c.budget_chars(SYSTEM.rstrip() + "\n\n" + SCHEMA.instructions()) - NOTE_RESERVE


# --------------------------------------------------------------- the budget
def test_defaults_are_conservative_and_explicit():
    b = OllamaBudget(8192)
    assert (b.chars_per_token, b.reserved_output_tokens, b.safety_margin_tokens) == (2.5, 1024, 512)
    assert b.effective_input_budget == 8192 - 1024 - 512 == 6656
    assert b.chars_per_token < 4  # characters / 4 underestimated real code tokens by up to 27 %
    assert b.tokens(10) == 4 and b.tokens(0) == 0  # rounded up, never optimistic


def test_1_below_the_limit_is_sent_untouched(lab_home, fake):
    result = run(cap(lab_home), [("goal", "small goal")])
    assert result.ok and result.budget == {} and result.trimmed == [] and len(fake.sent) == 1


def test_2_exactly_at_the_effective_limit_is_sent_untouched(lab_home, fake):
    c = cap(lab_home)
    text = "x" * (fit_budget(c) - 2)  # fit_sections counts 2 separator chars per section
    result = run(c, [("documentation", text)])
    assert result.ok and result.trimmed == [] and text in fake.sent[0]["messages"][1]["content"]
    assert c.budget.tokens(sent_chars(fake.sent[0])) <= c.budget.effective_input_budget


def test_3_slightly_above_is_trimmed_and_recorded(lab_home, fake):
    c = cap(lab_home)
    result = run(c, [("goal", "g"), ("documentation", "x" * (fit_budget(c) + 50))])
    assert result.ok and result.budget["reason"] == "ollama_context_budget"
    assert result.budget["shortened_sections"] == ["documentation"] and result.budget["estimated_tokens_removed"] > 0
    assert c.budget.tokens(sent_chars(fake.sent[0])) <= c.budget.effective_input_budget


def test_4_far_above_is_trimmed_to_the_budget(lab_home, fake):
    c = cap(lab_home)
    result = run(c, [("goal", "g"), ("graph", "q" * 200_000), ("documentation", "d" * 200_000)])
    assert result.ok and result.budget["original_estimated_tokens"] > 100_000
    assert "documentation" in result.budget["removed_sections"]
    assert c.budget.tokens(sent_chars(fake.sent[0])) <= c.budget.effective_input_budget


def test_5_trimming_is_deterministic(lab_home, fake):
    sections = [("goal", "g"), ("relevant_files", "## a.py\n" + "a" * 9000 + "\n## b.py\n" + "b" * 9000),
                ("documentation", "d" * 20_000)]
    first, second = run(cap(lab_home), sections), run(cap(lab_home), sections)
    assert first.budget == second.budget and fake.sent[0] == fake.sent[1]


def test_6_output_reserve_is_explicit_and_never_zero(lab_home, fake):
    log = Log()
    run(cap(lab_home, log, OLLAMA_OUTPUT_RESERVE_TOKENS="2048"), [("goal", "g")])
    assert log.events[-1]["reserved_output_tokens"] == 2048
    assert log.events[-1]["effective_input_budget"] == 8192 - 2048 - 512
    run(cap(lab_home, log), [("goal", "g")])  # not configured: the documented default, recorded
    assert log.events[-1]["reserved_output_tokens"] == 1024


def test_7_safety_margin_is_applied(lab_home):
    assert cap(lab_home, OLLAMA_CONTEXT_SAFETY_MARGIN="1000").budget.effective_input_budget == 8192 - 1024 - 1000
    assert cap(lab_home, OLLAMA_CONTEXT_SAFETY_MARGIN="0").budget.effective_input_budget == 8192 - 1024


def test_8_chars_per_token_is_configurable(lab_home, fake):
    log = Log()
    c = cap(lab_home, log, OLLAMA_CHARS_PER_TOKEN="3.0")
    assert c.budget.chars_per_token == 3.0 and c.budget.chars(1000) == 3000
    run(c, [("goal", "g" * 300)])
    assert log.events[-1]["chars_per_token"] == 3.0
    assert log.events[-1]["estimated_input_tokens"] == c.budget.tokens(sent_chars(fake.sent[0]))


@pytest.mark.parametrize("value", ["abc", "0", "-1", ""])
def test_9_invalid_num_ctx_is_unavailable_without_a_call(lab_home, fake, value):
    result = run(cap(lab_home, OLLAMA_NUM_CTX=value), [("goal", "g")])
    assert result.degraded and "OLLAMA_NUM_CTX" in result.reason and fake.sent == []


@pytest.mark.parametrize(("key", "value", "text"), [
    ("OLLAMA_OUTPUT_RESERVE_TOKENS", "0", "never reserve zero"),
    ("OLLAMA_OUTPUT_RESERVE_TOKENS", "-10", "never reserve zero"),
    ("OLLAMA_OUTPUT_RESERVE_TOKENS", "lots", "numbers expected"),
    ("OLLAMA_CONTEXT_SAFETY_MARGIN", "-1", ">= 0"),
    ("OLLAMA_CHARS_PER_TOKEN", "0", "out of range"),
])
def test_10_invalid_budget_settings_are_unavailable(lab_home, fake, key, value, text):
    result = run(cap(lab_home, **{key: value}), [("goal", "g")])
    assert result.degraded and text in result.reason and fake.sent == []


def test_11_impossible_budget(lab_home, fake):
    budget, why = ollama_budget(load_settings(lab_home, overrides={**ON, "OLLAMA_NUM_CTX": "1500"}))
    assert budget is None and "impossible budget" in why and "-36 input tokens" in why
    assert run(cap(lab_home, OLLAMA_NUM_CTX="1500"), [("goal", "g")]).degraded and fake.sent == []


def test_12_removed_sections_and_files_are_recorded(lab_home, fake):
    log = Log()
    c = cap(lab_home, log)
    files = "\n".join(f"## pkg/mod{i}.py\n" + "x" * 3000 for i in range(10))
    result = run(c, [("goal", "g"), ("relevant_files", files), ("documentation", "d" * 50_000)])
    trim = result.budget
    assert trim["removed_sections"] == ["documentation"] and trim["shortened_sections"] == ["relevant_files"]
    assert trim["removed_files"] and all(f.startswith("pkg/mod") for f in trim["removed_files"])
    assert trim["effective_input_budget"] == 6656
    assert log.events[-1]["budget_trim"] == trim and log.events[-1]["estimated_tokens_removed"] > 0


# ------------------------------------------------------------- truncation
@pytest.mark.parametrize("usage", [
    {"done_reason": "length", "prompt_eval_count": 3000, "eval_count": 900},
    {"done_reason": "stop", "prompt_eval_count": 7500, "eval_count": 692},  # 8192: window exhausted
])
def test_13_14_provider_reported_truncation_is_unavailable(lab_home, monkeypatch, usage):
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(**usage))
    result = run(cap(lab_home), [("goal", "g")])
    assert result.degraded and result.availability.value == "unavailable"
    assert result.reason.startswith("possible_context_truncation") and result.data is None  # never a success


def test_no_metadata_is_never_a_false_truncation(lab_home, monkeypatch):
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(done_reason=None, prompt_eval_count=None,
                                                                  eval_count=None))
    result = run(cap(lab_home), [("goal", "g")])
    assert result.ok and "truncation" not in result.reason
    budget = OllamaBudget(8192)
    assert possible_truncation({}, budget) == "" and possible_truncation({"done_reason": "stop"}, budget) == ""


def test_15_truncation_takes_the_deterministic_path(lab_home, monkeypatch, tmp_path):
    from ai_lab.capabilities.research import research
    from ai_lab.execution import Workspace
    reply = json.dumps({"schema_version": 1, "summary": "s", "relevant_files": [], "dependencies": [],
                        "architecture": [], "risks": [], "questions": [], "evidence": []})
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(done_reason="length", reply=reply))
    notes = asyncio.run(research(cap(lab_home), Workspace(tmp_path), "goal", "brief", "", []))
    assert notes.text == "" and notes.record()["reason"].startswith("possible_context_truncation")


@pytest.mark.parametrize("size", [100, 5_000, 16_000, 16_700, 40_000, 400_000])
def test_16_nothing_is_ever_sent_above_the_budget(lab_home, fake, size):
    c = cap(lab_home)
    run(c, [("goal", "g" * 150), ("phase", "p" * 150), ("documentation", "d" * size), ("graph", "q" * size)])
    for payload in fake.sent:
        assert c.budget.tokens(sent_chars(payload)) <= c.budget.effective_input_budget


def test_17_existing_context_budget_priorities_are_respected(lab_home, fake):
    c = cap(lab_home)
    result = run(c, [("goal", "GOAL-TEXT"), ("graph", "q" * 6000), ("documentation", "d" * 20_000)])
    message = fake.sent[0]["messages"][1]["content"]
    assert "GOAL-TEXT" in message  # protected section kept
    cut = result.budget["removed_sections"] + result.budget["shortened_sections"]
    assert cut == ["documentation"]  # the lowest priority is cut first (shortened or removed by the Context Budget)
    assert "q" * 6000 in message  # the higher-priority graph section is untouched


def test_18_disabled_capabilities_compute_no_budget_and_change_nothing(lab_home, monkeypatch):
    from ai_lab.capabilities import base
    from ai_lab.orchestrator import Orchestrator
    monkeypatch.setattr(base, "ollama_budget", lambda *a: (_ for _ in ()).throw(AssertionError("not when off")))
    settings = load_settings(lab_home)  # every OLLAMA_*_ENABLED is false by default
    orch = Orchestrator(settings, out=lambda _: None)
    orch.prepare("t")
    assert orch.capabilities.enabled == {}
    assert Capability("research", settings).budget is None


def test_metrics_keep_estimates_and_real_tokens_apart(lab_home, monkeypatch):
    log = Log()
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(prompt_eval_count=321, eval_count=45))
    run(cap(lab_home, log), [("goal", "g"), ("documentation", "d" * 50_000)])
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(done_reason="length"))
    run(cap(lab_home, log), [("goal", "g")])
    event = next(e for e in log.events if e["action"] == "capability_call")
    for key in ("estimated_input_tokens", "provider_input_tokens", "provider_output_tokens", "effective_input_budget",
                "reserved_output_tokens", "safety_margin_tokens", "estimated_tokens_removed"):
        assert key in event, key
    assert event["provider_input_tokens"] == 321 and event["estimated_input_tokens"] != 321
    rows = capability_metrics(log.events)["research"]
    assert rows["budget_trims"] == 1 and rows["estimated_tokens_removed"] > 0 and rows["possible_truncations"] == 1
