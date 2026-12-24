"""O2.1: Research worker - only verified citations reach the Developer. Ollama faked (not installed)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, ORIGINAL, TEST_FILE, _setup

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.capabilities import Capability
from ai_lab.capabilities.citations import verify_citation
from ai_lab.capabilities.research import render
from ai_lab.errors import ProviderUnavailableError
from ai_lab.execution import Workspace
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.context import ContextBuilder
from ai_lab.providers import ollama as ollama_module
from ai_lab.providers.factory import ProviderFactory

REAL_QUOTE = "def add(a, b):\n    return a + b"
INVENTED = "def multiply(a, b):  # invented"
RESEARCH_ON = {"OLLAMA_RESEARCH_ENABLED": "true", "RESEARCH_PROVIDER": "ollama", "RESEARCH_MODEL": "m",
               "OLLAMA_NUM_CTX": "8192", "SECURITY_REVIEW": "off"}
SUMMARY_ON = {"OLLAMA_SUMMARY_ENABLED": "true", "SUMMARY_PROVIDER": "ollama", "SUMMARY_MODEL": "m",
              "OLLAMA_NUM_CTX": "8192", "SECURITY_REVIEW": "off"}


def research_reply(evidence=None, risks=None, **over):
    """Schema v2 (H5): observed / inferred / unknown."""
    data = {"schema_version": 2, "summary": "calc.py holds add/sub; tests import them.",
            "observed": {"files": ["calc.py", "nope/missing.py"], "symbols": [], "dependencies": [],
                         "architecture": [],
                         "evidence": evidence if evidence is not None else [
                             {"file": "calc.py", "start_line": 1, "end_line": 2, "quote": REAL_QUOTE, "claim": "add"},
                             {"file": "calc.py", "start_line": 1, "end_line": 2, "quote": INVENTED,
                              "claim": "fake"}]},
            "inferred": {"architecture": ["flat module"], "dependencies": [],
                         "risks": risks if risks is not None else ["sub has no test"]},
            "unknown": [], "questions": []}
    data.update(over)
    return json.dumps(data)


SUMMARY_REPLY = json.dumps({"schema_version": 2, "summary": "calc.py was patched", "what_changed": ["patched calc.py"],
                            "problems_observed": [], "resolved": ["add() fixed"], "next_steps": ["next phase"]})


class FakeOllama:
    """The real OllamaProvider with its HTTP call replaced; routes by worker."""

    def __init__(self, research=None, summary=SUMMARY_REPLY, error=None):
        self.research, self.summary, self.error, self.sent = research or research_reply(), summary, error, []

    def __call__(self, method, url, provider, payload=None, headers=None, timeout=300):
        self.sent.append(payload)
        if self.error:
            raise self.error
        system = payload["messages"][0]["content"]
        reply = self.research if "Research worker" in system else self.summary
        return {"message": {"content": reply}, "prompt_eval_count": 500, "eval_count": 80}


def _run(settings, dev_replies, reviews=(APPROVE,)):
    dev = ScriptedLLM(list(dev_replies))
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM(list(reviews))),
                        out=lambda _: None)
    return asyncio.run(orch.run("tidy calc", use_planner=False)), dev


REWRITE = "SUMMARY: rewrite\n<<<FILE: calc.py\n" + ORIGINAL.replace("a + b", "b + a") + "FILE>>>\n" + TEST_FILE


# ---------------------------------------------------------------- citations
@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path)
    w.write_file("calc.py", ORIGINAL)
    (tmp_path / ".env").write_text("API_KEY=secret-value-123\n")
    return w


def cite(**over):
    return {"file": "calc.py", "start_line": 1, "end_line": 2, "quote": REAL_QUOTE, "claim": "c", **over}


def test_valid_citation(ws):
    assert verify_citation(ws, cite()).verified


@pytest.mark.parametrize(("citation", "reason"), [
    (cite(file="ghost.py"), "does not exist"),
    (cite(file="../outside.py"), "outside the workspace"),
    (cite(file=".env", quote="API_KEY"), "does not exist or is not readable"),  # protected: never read
    (cite(start_line=500, end_line=502), "does not exist"),
    (cite(start_line=3, end_line=1), "does not exist"),
    (cite(start_line=True, end_line=2), "does not exist"),
    (cite(quote=INVENTED), "does not appear"),
    (cite(start_line=5, end_line=6), "does not appear"),     # real text, wrong lines
    (cite(quote=""), "too short"),
    ("just a string", "not an object"),
])
def test_invalid_citations_are_unverified(ws, citation, reason):
    result = verify_citation(ws, citation)
    assert not result.verified and reason in result.reason


def test_render_keeps_only_verified_evidence_and_existing_files(ws):
    notes = render(ws, json.loads(research_reply()))
    assert "calc.py:1-2" in notes.text and INVENTED not in notes.text and "nope/missing.py" not in notes.text
    record = notes.record()
    assert record["verified_citations"] == 1 and record["unverified_citations"] == 1
    assert "WITHHELD: 2 reference(s)" in notes.text and "(1 citation, 1 file)" in notes.text
    assert 'trusted="false"' in notes.text and "only OBSERVED items were verified" in notes.text


def test_research_output_is_capped_and_the_cut_is_recorded(ws):
    big = json.loads(research_reply(risks=[f"risk number {i} " + "x" * 200 for i in range(50)]))
    notes = render(ws, big, max_chars=1500)
    assert len(notes.text) <= 1500 + 400  # cap plus the fixed envelope
    assert any(t.startswith("INFERRED:") and "dropped" in t for t in notes.trimmed)


# --------------------------------------------------------------- orchestrator
@needs_git
def test_research_disabled_keeps_the_developer_context_unchanged(lab_home, monkeypatch):
    asked = []
    real = ProviderFactory.create
    monkeypatch.setattr(ProviderFactory, "create",
                        classmethod(lambda cls, name, cfg: asked.append(name) or real(name, cfg)))
    state, dev = _run(_setup(lab_home, {"SECURITY_REVIEW": "off"}), [REWRITE])
    prompt = dev.calls[0]["messages"][0]["content"]
    assert "RESEARCH NOTES" not in prompt and "PREVIOUS ITERATION SUMMARY" not in prompt
    assert "research" not in state.iterations[0] and "summary" not in state.iterations[0]
    assert "ollama" not in asked
    assert not list((lab_home / "workspace" / "project" / ".project").rglob("ITERATION_SUMMARY.md"))


def test_builder_output_is_identical_without_auxiliary_sections(ws):
    builder = ContextBuilder(ws)
    assert builder.build("g", phase_brief="b") == builder.build("g", phase_brief="b", research="", summary="")
    assert builder.build_hybrid("g").text == builder.build_hybrid("g", research="", summary="").text


@needs_git
def test_research_enabled_only_verified_citations_reach_the_developer(lab_home, monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(ollama_module, "request_json", fake)
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    prompt = dev.calls[0]["messages"][0]["content"]
    assert "# RESEARCH NOTES" in prompt and "calc.py:1-2" in prompt
    assert INVENTED not in prompt and "nope/missing.py" not in prompt  # unverified never reaches the Developer
    info = state.iterations[0]["research"]
    assert info["ok"] and info["verified_citations"] == 1 and info["unverified_citations"] == 1
    assert next(r["reason"] for r in info["rejected"] if r["kind"] == "citation").startswith("quote does not appear")
    research_prompt = fake.sent[0]["messages"][1]["content"]
    assert "1| def add(a, b):" in research_prompt  # numbered excerpts so the model can cite lines
    assert fake.sent[0]["options"]["num_ctx"] == 8192


@pytest.mark.parametrize("reply", [
    research_reply(schema_version=1), research_reply(schema_version=3), research_reply(schema_version="2"), "no json",
    json.dumps({"schema_version": 2, "summary": "only this"}),
])
@needs_git
def test_bad_research_reply_degrades_to_the_existing_context(lab_home, monkeypatch, reply):
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(research=reply))
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    assert "RESEARCH NOTES" not in dev.calls[0]["messages"][0]["content"]
    info = state.iterations[0]["research"]
    assert not info["ok"] and "invalid reply" in info["reason"]
    assert state.status == "completed"  # never blocks


@needs_git
def test_ollama_absent_degrades_deterministically(lab_home, monkeypatch):
    monkeypatch.setattr(ollama_module, "request_json",
                        FakeOllama(error=ProviderUnavailableError("ollama: cannot reach", "ollama")))
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    assert state.status == "completed" and "RESEARCH NOTES" not in dev.calls[0]["messages"][0]["content"]
    assert state.iterations[0]["research"]["availability"] == "unavailable"


def test_research_prompt_is_fitted_to_num_ctx_and_trim_recorded(tmp_path, monkeypatch, lab_home):
    from ai_lab.capabilities.research import research
    from ai_lab.config import load_settings
    fake = FakeOllama()
    monkeypatch.setattr(ollama_module, "request_json", fake)
    w = Workspace(tmp_path)
    w.write_file("calc.py", ORIGINAL)
    cap = Capability("research", load_settings(lab_home, overrides={**RESEARCH_ON, "OLLAMA_NUM_CTX": "2500"}))
    notes = asyncio.run(research(cap, w, "goal", "brief", "graph line\n" * 2000, ["calc.py"]))
    assert notes.result.ok and any(t.startswith("graph") for t in notes.record()["trimmed"])
