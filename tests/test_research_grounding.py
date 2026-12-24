"""H5: Research schema v2 - OBSERVED / INFERRED / UNKNOWN. Nothing the model says reaches the Developer as
observed unless the workspace confirms it (filesystem, repo map, Graphify, manifests). Ollama faked.

Reproduces the real validation case: with an almost empty project, qwen2.5-coder:7b invented files, modules
and dependencies."""

import json

import pytest
from conftest import REPO_ROOT, needs_git
from test_patches import ORIGINAL, _setup
from test_research import REAL_QUOTE, RESEARCH_ON, REWRITE, FakeOllama, _run

from ai_lab.capabilities import base as capabilities_base
from ai_lab.capabilities import research as research_module
from ai_lab.capabilities.research import (
    INFERRED_TITLE,
    OBSERVED_TITLE,
    RESEARCH_SCHEMA,
    UNKNOWN_TITLE,
    render,
)
from ai_lab.errors import AgentOutputError, ProviderUnavailableError
from ai_lab.execution import Workspace
from ai_lab.metrics import _events, research_metrics
from ai_lab.providers import ollama as ollama_module
from ai_lab.providers.factory import ProviderFactory

SERVICE = ("from src.auth.repository import UserRepository\n\n\nclass AuthService:\n    def login(self, user):\n"
           "        return UserRepository().find(user)\n")
REPOSITORY = "class UserRepository:\n    def find(self, user):\n        return user\n"
PYPROJECT = '[project]\nname = "demo"\ndependencies = [\n  "fastapi>=0.110",\n  "pydantic",\n]\n'


def reply(observed=None, inferred=None, **over):
    data = {"schema_version": 2, "summary": "The auth service delegates to the repository.",
            "observed": {"files": [], "symbols": [], "dependencies": [], "architecture": [], "evidence": [],
                         **(observed or {})},
            "inferred": {"architecture": [], "dependencies": [], "risks": [], **(inferred or {})},
            "unknown": [], "questions": []}
    data.update(over)
    return data


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path)
    w.write_file("calc.py", ORIGINAL)
    w.write_file("src/__init__.py", "")
    w.write_file("src/auth/__init__.py", "")
    w.write_file("src/auth/service.py", SERVICE)
    w.write_file("src/auth/repository.py", REPOSITORY)
    w.write_file("pyproject.toml", PYPROJECT)
    (tmp_path / ".env").write_text("API_KEY=secret-value-123\n")
    return w


def section(text: str, title: str) -> str:
    """The lines under one title, up to the next title: categories are never mixed."""
    start = text.index(title + ":")
    ends = [text.find(t, start + 1) for t in (OBSERVED_TITLE + ":", INFERRED_TITLE + ":", UNKNOWN_TITLE + ":",
                                               "OPEN QUESTIONS", "WITHHELD:", "</capability_output>")]
    return text[start:min(e for e in ends if e > start)]


def rejected(notes, kind):
    return {json.dumps(r["item"]) if isinstance(r["item"], dict) else r["item"]: r["reason"]
            for r in notes.rejected if r["kind"] == kind}


# ------------------------------------------------------------------ schema
def test_1_schema_v2_is_valid_and_the_o2_sample_follows_it():
    data = RESEARCH_SCHEMA.parse(json.dumps(reply()))
    assert data["schema_version"] == 2 and set(data) == {"schema_version", "summary", "observed", "inferred",
                                                         "unknown", "questions"}
    sample = (REPO_ROOT / "docs" / "o2" / "research_sample_projecto_prueba.json").read_text(encoding="utf-8")
    assert RESEARCH_SCHEMA.parse(sample)["observed"]["files"]


@pytest.mark.parametrize(("data", "why"), [
    (reply(observed=None, inferred=None) | {"observed": []}, "wrong type for ['observed']"),
    ({**reply(), "observed": {"files": [], "dependencies": [], "architecture": [], "evidence": []}},
     "missing observed.['symbols']"),
    (reply(inferred={"risks": "one risk"}), "wrong type for inferred.['risks']"),
    ({k: v for k, v in reply().items() if k != "unknown"}, "missing ['unknown']"),
])
def test_20_wrong_schema_is_rejected_whole(data, why):
    with pytest.raises(AgentOutputError, match=__import__("re").escape(why)):
        RESEARCH_SCHEMA.parse(json.dumps(data))


@pytest.mark.parametrize("version", [1, 3, "2", None, True])
def test_21_unknown_version_is_rejected(version):
    with pytest.raises(AgentOutputError, match="schema_version"):
        RESEARCH_SCHEMA.parse(json.dumps(reply(schema_version=version)))


# --------------------------------------------------------------- observed
def test_2_valid_observations_carry_their_evidence(ws):
    notes = render(ws, reply(observed={
        "files": ["calc.py", "src/auth"],
        "symbols": [{"symbol": "AuthService", "file": "src/auth/service.py", "kind": "class"}, "add"],
        "dependencies": ["fastapi", "pydantic>=2"],
        "architecture": [{"from": "src/auth/service.py", "to": "src/auth/repository.py", "relation": "imports"}],
        "evidence": [{"file": "calc.py", "start_line": 1, "end_line": 2, "quote": REAL_QUOTE, "claim": "adds"}]}))
    assert notes.rejected == []
    assert {"type": "file", "path": "calc.py", "source": "filesystem", "verified": True} in notes.observed
    assert {"type": "directory", "path": "src/auth", "source": "filesystem", "verified": True} in notes.observed
    assert {"type": "symbol", "symbol": "AuthService", "path": "src/auth/service.py", "line": 4,
            "source": "repo_map", "verified": True} in notes.observed
    assert {"type": "symbol", "symbol": "add", "path": "calc.py", "line": 1, "source": "repo_map",
            "verified": True} in notes.observed
    assert {"type": "dependency", "name": "fastapi", "path": "pyproject.toml", "line": 4, "source": "manifest",
            "verified": True} in notes.observed
    assert {"type": "relation", "path": "src/auth/service.py", "to": "src/auth/repository.py",
            "relation": "imports", "source": "repo_map", "verified": True} in notes.observed
    assert any(o["type"] == "citation" and o["tool"] == "citations" for o in notes.observed)
    observed = section(notes.text, OBSERVED_TITLE)
    assert "symbol AuthService defined at src/auth/service.py:4 [repo_map]" in observed
    assert "dependency pydantic declared in pyproject.toml:5 [manifest]" in observed
    assert "calc.py:1: adds" in section(notes.text, INFERRED_TITLE)  # the model's reading of a real quote


def test_3_4_inferences_and_unknowns_are_kept_and_labelled(ws):
    notes = render(ws, reply(inferred={"architecture": ["AuthService probably handles user access"],
                                       "dependencies": [{"name": "fastapi", "reason": "likely serves the API"}],
                                       "risks": ["login has no tests"]},
                             unknown=["Could not determine whether Redis is used."]))
    inferred = section(notes.text, INFERRED_TITLE)
    assert "AuthService probably handles user access" in inferred and "login has no tests" in inferred
    assert "dependency fastapi: likely serves the API" in inferred
    assert "Could not determine whether Redis is used." in section(notes.text, UNKNOWN_TITLE)
    assert not any(o for o in notes.observed if o.get("type") != "citation")  # nothing promoted to observed


def test_observed_text_without_a_relation_is_demoted_to_inferred(ws):
    notes = render(ws, reply(observed={"architecture": ["layered service/repository design"]}))
    assert notes.demoted == ["layered service/repository design"]
    assert "layered service/repository design" in section(notes.text, INFERRED_TITLE)
    assert "layered" not in section(notes.text, OBSERVED_TITLE)


# ------------------------------------------------------------ rejections
def test_5_missing_file(ws):
    notes = render(ws, reply(observed={"files": ["ghost.py", "src/auth/ghost.py"]}))
    assert rejected(notes, "file") == {"ghost.py": "file does not exist", "src/auth/ghost.py": "file does not exist"}
    assert "ghost" not in notes.text and "WITHHELD: 2 reference(s)" in notes.text


def test_6_missing_module(ws):
    notes = render(ws, reply(observed={"symbols": [{"symbol": "src.billing", "kind": "module"},
                                                   {"symbol": "src.auth.service", "kind": "module"}]}))
    assert "src.billing does not resolve" in rejected(notes, "symbol")[json.dumps({"symbol": "src.billing",
                                                                                   "kind": "module"})]
    assert {"type": "module", "symbol": "src.auth.service", "path": "src/auth/service.py", "line": 1,
            "source": "filesystem", "verified": True} in notes.observed


def test_7_missing_symbol_or_wrong_file(ws):
    notes = render(ws, reply(observed={"symbols": [{"symbol": "PaymentService", "file": "src/auth/service.py"},
                                                   {"symbol": "AuthService", "file": "calc.py"}, "Logout"]}))
    reasons = list(rejected(notes, "symbol").values())
    assert reasons == ["symbol PaymentService not found in src/auth/service.py (repo map / Graphify)",
                       "symbol AuthService not found in calc.py (repo map / Graphify)",
                       "symbol Logout not found in the workspace (repo map / Graphify)"]
    assert notes.observed == []  # an existing symbol in another file is not silently "corrected"


def test_8_missing_dependency_becomes_unknown(ws):
    notes = render(ws, reply(observed={"dependencies": ["requests"]}, inferred={"dependencies": ["redis"]}))
    assert set(rejected(notes, "dependency")) == {"requests", "redis"}
    unknown = section(notes.text, UNKNOWN_TITLE)
    assert "`requests` is used" in unknown and "`redis` is used" in unknown
    assert "requests" not in section(notes.text, OBSERVED_TITLE) and "redis" not in notes.text.split(UNKNOWN_TITLE)[0]


def test_9_invalid_citation(ws):
    notes = render(ws, reply(observed={"evidence": [
        {"file": "calc.py", "start_line": 1, "end_line": 2, "quote": "def multiply(a, b):", "claim": "fake"}]}))
    assert next(iter(rejected(notes, "citation").values())).startswith("quote does not appear")
    assert "multiply" not in notes.text and "fake" not in notes.text


def test_10_11_paths_outside_the_workspace_and_protected_files(ws):
    notes = render(ws, reply(observed={"files": ["../outside.py", "C:/Windows/win.ini", "/etc/passwd", ".env",
                                                 ".git/config"]}))
    reasons = rejected(notes, "file")
    assert all(reasons[p].startswith("outside the workspace or not allowed") for p in
               ("../outside.py", "C:/Windows/win.ini", "/etc/passwd", ".git/config"))
    assert reasons[".env"] == "protected file (never read nor cited)"
    assert notes.observed == [] and "secret-value" not in notes.text


def test_inferences_cannot_invent_files(ws):
    notes = render(ws, reply(summary="Edit src/auth.py to add tokens.",
                             inferred={"architecture": ["fake.py wires the app", "service.py holds AuthService"],
                                       "risks": ["calc.py has no tests", "a Node.js frontend may be added"]},
                             questions=["Should utils/helpers.py be split?"]))
    inferred = section(notes.text, INFERRED_TITLE)
    assert "service.py holds AuthService" in inferred and "calc.py has no tests" in inferred  # real (by basename)
    assert "a Node.js frontend may be added" in inferred  # a technology name, not a file
    assert "fake.py" not in notes.text and "src/auth.py" not in notes.text and "helpers" not in notes.text
    assert {r["kind"] for r in notes.rejected} == {"summary", "architecture", "question"}


# ---------------------------------------------------------- confirmations
def test_12_graphify_confirms_symbols_and_relations(ws):
    graph = {"nodes": [{"id": "svc", "label": "service.py", "source_file": "src/auth/service.py", "source_location": "L1"},
                       {"id": "svc_auth", "label": "AuthService", "source_file": "src/auth/service.py",
                        "source_location": "L4"},
                       {"id": "repo", "label": "repository.py", "source_file": "src/auth/repository.py",
                        "source_location": "L1"},
                       {"id": "ghost", "label": "GhostService", "source_file": "src/ghost.py", "source_location": "L1"}],
             "links": [{"source": "svc", "target": "repo", "relation": "imports_from"}]}
    ws.write_file("graphify-out/graph.json", json.dumps(graph), internal=True)
    notes = render(ws, reply(observed={
        "symbols": ["AuthService", "GhostService"],
        "architecture": [{"from": "src/auth/service.py", "to": "src/auth/repository.py"}]}))
    assert {"type": "symbol", "symbol": "AuthService", "path": "src/auth/service.py", "line": 4,
            "source": "graphify", "verified": True} in notes.observed
    assert {"type": "relation", "path": "src/auth/service.py", "to": "src/auth/repository.py",
            "relation": "imports_from", "source": "graphify", "verified": True} in notes.observed
    assert "GhostService" in rejected(notes, "symbol")  # a stale graph node whose file is gone is not enough


def test_13_repo_map_confirms_methods(ws):
    notes = render(ws, reply(observed={"symbols": [{"symbol": "AuthService.login", "file": "src/auth/service.py"},
                                                   {"symbol": "AuthService.logout", "file": "src/auth/service.py"}]}))
    assert {"type": "symbol", "symbol": "AuthService.login", "path": "src/auth/service.py", "line": 5,
            "source": "repo_map", "verified": True} in notes.observed
    assert list(rejected(notes, "symbol")) == [json.dumps({"symbol": "AuthService.logout",
                                                           "file": "src/auth/service.py"})]


def test_18_metrics_record_and_logs(ws):
    notes = render(ws, reply(observed={"files": ["calc.py", "ghost.py"], "dependencies": ["requests"]},
                             inferred={"risks": ["calc.py has no tests"]}, unknown=["auth backend"]))
    record = notes.record()
    assert {k: record[k] for k in record if k.startswith("research_")} == {
        "research_observations": 1, "research_inferences": 2, "research_unknowns": 2,
        "research_rejected_references": 2, "research_verified_references": 1}
    events = [{"action": "research_result", "result": True, **{k: v for k, v in record.items() if k != "ok"}},
              {"action": "research_result", "result": False, "reason": "unavailable"}]
    assert research_metrics(events) == {"research_calls": 2, "research_failures": 1, "research_observations": 1,
                                         "research_inferences": 2, "research_unknowns": 2,
                                         "research_rejected_references": 2, "research_verified_references": 1}


# ------------------------------------------------------------ orchestrator
INVENTED_CASE = reply(
    summary="The project uses src/auth.py for login and fake.py as the entry point.",
    observed={"files": ["README.md", "fake.py", "src/auth.py"], "symbols": [{"symbol": "login", "file": "src/auth.py"},
                                                                          {"symbol": "add", "file": "calc.py"}],
              "dependencies": ["requests"], "architecture": [{"from": "fake.py", "to": "src/auth.py"}]},
    inferred={"architecture": ["fake.py calls src/auth.py", "calc.py is a flat module"], "dependencies": ["requests"],
              "risks": ["add() has no input validation"]},
    unknown=["Could not determine how the project is deployed."])


@needs_git
def test_real_case_invented_files_modules_and_dependencies_never_reach_the_developer(lab_home, monkeypatch):
    """H5.12: almost empty workspace + small README; the model invents fake.py, src/auth.py and `requests`."""
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(research=json.dumps(INVENTED_CASE)))
    settings = _setup(lab_home, RESEARCH_ON)
    (settings.workspace / "README.md").write_text("# calc\nA tiny calculator.\n", encoding="utf-8")
    state, dev = _run(settings, [REWRITE])
    prompt = dev.calls[0]["messages"][0]["content"]
    observed = section(prompt, OBSERVED_TITLE)
    assert "file README.md exists [filesystem]" in observed and "symbol add defined at calc.py:1" in observed
    for invented in ("fake.py", "src/auth.py", "requests"):
        assert invented not in observed  # 17. never as observed
    assert "fake.py" not in prompt and "src/auth.py" not in prompt  # nor anywhere else
    assert "`requests` is used" in section(prompt, UNKNOWN_TITLE)  # only as UNKNOWN
    assert "calc.py is a flat module" in section(prompt, INFERRED_TITLE)  # 15. clearly labelled
    assert "Could not determine how the project is deployed." in section(prompt, UNKNOWN_TITLE)  # 16. kept
    info = state.iterations[0]["research"]
    assert info["ok"] and info["schema_version"] == 2
    kinds = sorted(r["kind"] for r in info["rejected"])
    assert kinds == ["architecture", "dependency", "dependency", "file", "file", "relation", "summary", "symbol"]
    logs = _events(settings.logs_dir / "agents.log")
    event = next(e for e in logs if e.get("action") == "research_result")
    assert event["research_rejected_references"] == 8 and event["research_observations"] == 2


@needs_git
def test_14_real_observations_reach_the_developer(lab_home, monkeypatch):
    data = reply(observed={"files": ["calc.py"], "symbols": ["sub"],
                           "evidence": [{"file": "calc.py", "start_line": 1, "end_line": 2, "quote": REAL_QUOTE,
                                         "claim": "add() is the target"}]})
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(research=json.dumps(data)))
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    observed = section(dev.calls[0]["messages"][0]["content"], OBSERVED_TITLE)
    assert "file calc.py exists [filesystem]" in observed and "symbol sub defined at calc.py:5 [repo_map]" in observed
    assert "calc.py:1-2 `def add(a, b): return a + b` [filesystem]" in observed
    assert state.iterations[0]["research"]["research_observations"] == 3


@needs_git
def test_19_ollama_failure_keeps_the_previous_context(lab_home, monkeypatch):
    monkeypatch.setattr(ollama_module, "request_json",
                        FakeOllama(error=ProviderUnavailableError("ollama: cannot reach", "ollama")))
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    assert "RESEARCH NOTES" not in dev.calls[0]["messages"][0]["content"] and state.status == "completed"
    info = state.iterations[0]["research"]
    assert not info["ok"] and info["research_observations"] == 0 and info["schema_version"] is None


@needs_git
def test_20_wrong_schema_degrades_to_the_previous_context(lab_home, monkeypatch):
    bad = {**INVENTED_CASE, "observed": ["fake.py"]}
    monkeypatch.setattr(ollama_module, "request_json", FakeOllama(research=json.dumps(bad)))
    state, dev = _run(_setup(lab_home, RESEARCH_ON), [REWRITE])
    assert "RESEARCH NOTES" not in dev.calls[0]["messages"][0]["content"]
    assert "fake.py" not in dev.calls[0]["messages"][0]["content"]
    assert "invalid reply" in state.iterations[0]["research"]["reason"]


@needs_git
def test_22_research_disabled_changes_nothing(lab_home, monkeypatch):
    def forbidden(*_a, **_k):
        raise AssertionError("must not run when OLLAMA_RESEARCH_ENABLED=false")

    providers = []
    real = ProviderFactory.create
    monkeypatch.setattr(ProviderFactory, "create",
                        classmethod(lambda cls, name, cfg: providers.append(name) or real(name, cfg)))
    monkeypatch.setattr(capabilities_base, "ollama_budget", forbidden)       # no budget computed
    monkeypatch.setattr(research_module, "research", forbidden)             # never executed
    monkeypatch.setattr(research_module, "ReferenceIndex", forbidden)       # no verification either
    monkeypatch.setattr(ollama_module, "request_json", forbidden)
    settings = _setup(lab_home, {"OLLAMA_RESEARCH_ENABLED": "false", "RESEARCH_PROVIDER": "ollama"})
    state, dev = _run(settings, [REWRITE])
    assert state.status == "completed" and "ollama" not in providers       # provider never initialized
    assert "RESEARCH NOTES" not in dev.calls[0]["messages"][0]["content"]  # context unchanged
    assert "research" not in state.iterations[0]                           # state unchanged
    assert not any(e.get("action") == "research_result" for e in _events(settings.logs_dir / "agents.log"))
    written = {p.name for p in (settings.workspace / ".project").rglob("*") if p.is_file()}
    assert not any("RESEARCH_NOTES" in n for n in written)
