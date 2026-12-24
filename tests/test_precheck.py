"""O3.2: security pre-scan - SIGNAL -> deterministic verification -> FINDING. Ollama faked (not installed)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git
from test_severity import APPROVE, CLEAN, RUNNER

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.capabilities.precheck import promote
from ai_lab.config import load_settings
from ai_lab.errors import ProviderUnavailableError
from ai_lab.evaluation import EvaluationEngine, EvaluationInput, Status
from ai_lab.execution import Workspace
from ai_lab.orchestrator import Orchestrator
from ai_lab.providers import ollama as ollama_module
from ai_lab.secret_guard import Redactor
from ai_lab.security.severity import INVALID, MISSING

LINE = "    return subprocess.run(cmd, check=False)"
ON = {"OLLAMA_SECURITY_PRECHECK_ENABLED": "true", "SECURITY_PRECHECK_PROVIDER": "ollama",
      "SECURITY_PRECHECK_MODEL": "m", "OLLAMA_NUM_CTX": "8192", "MAX_ITERATIONS": "3"}


def signal(**over):
    return {"file": "runner.py", "line": 5, "end_line": 5, "code_evidence": "subprocess.run(cmd, check=False)",
            "severity": "critical", "category": "injection", "description": "cmd is user controlled",
            "reason": "no validation", **over}


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path)
    w.write_file("runner.py", "import subprocess\n\n\ndef run(cmd):\n" + LINE + "\n")
    return w


def promoted(ws, s):
    return promote(ws, s, Redactor())


# ------------------------------------------------------------ the 8 cases
def test_1_signal_with_verifiable_evidence_becomes_a_finding(ws):
    finding, _ = promoted(ws, signal())
    assert finding is not None and finding.severity == "critical" and finding.category == "injection"
    assert finding.file == "runner.py" and finding.line == 5 and finding.source == "ollama-precheck"
    assert finding.verified is True


@pytest.mark.parametrize(("bad", "reason"), [
    (signal(code_evidence=""), "too short"),                                # 2. no evidence
    (signal(file="ghost.py"), "does not exist"),                            # 3. file does not exist
    (signal(line=90, end_line=90), "does not exist"),                       # 4. line does not exist
    (signal(code_evidence="os.system(cmd)"), "does not match"),             # 5. fragment not in the file
    (signal(line=1, end_line=1), "does not match"),                         # right code, wrong line
    (signal(file="../../etc/passwd"), "outside the workspace"),
])
def test_2_to_5_unverifiable_signals_stay_signals(ws, bad, reason):
    finding, summary = promoted(ws, bad)
    assert finding is None and reason in summary["reason_unverified"]


def test_6_signal_without_severity(ws):
    unverified, summary = promoted(ws, signal(severity=None, file="ghost.py"))
    assert unverified is None and summary["severity"] is None  # still a signal: H2 "invalid" does not apply yet
    verified, _ = promoted(ws, {k: v for k, v in signal().items() if k != "severity"})
    assert verified.severity == INVALID and verified.original_severity == MISSING  # promoted: H2 semantics
    check = EvaluationEngine().evaluate(EvaluationInput(security={"findings": [verified.to_dict()]})).check("security")
    assert check.status == Status.UNAVAILABLE  # never PASS, same engine logic as any other finding


def test_spanish_severity_is_normalized_centrally(ws):
    finding, _ = promoted(ws, signal(severity="Alta"))
    assert finding.severity == "high"


# --------------------------------------------------------- orchestrator
def _orch(lab_home, extra=None, replies=(RUNNER, RUNNER), reviews=(APPROVE, APPROVE)):
    settings = load_settings(lab_home, mode="autonomous", overrides={**ON, **(extra or {})})
    reviewer = ScriptedLLM(list(reviews))
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM(list(replies))),
                        reviewer=ReviewerAgent(reviewer), out=lambda _: None)
    return orch, reviewer


class FakeOllama:
    def __init__(self, replies, error=None):
        self.replies, self.error, self.sent = list(replies), error, []

    def __call__(self, method, url, provider, payload=None, headers=None, timeout=300):
        self.sent.append(payload)
        if self.error:
            raise self.error
        return {"message": {"content": self.replies.pop(0)}, "prompt_eval_count": 200, "eval_count": 40}


def reply(*signals):
    return json.dumps({"schema_version": 1, "signals": list(signals)})


@needs_git
def test_8_verified_critical_signal_blocks_through_the_existing_gate(lab_home, monkeypatch):
    fake = FakeOllama([reply(signal()), reply()])
    monkeypatch.setattr(ollama_module, "request_json", fake)
    orch, reviewer = _orch(lab_home)
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    first = state.iterations[0]
    sources = {s["source"]: s for s in first["security"]["sources"]}
    assert sources["precheck"]["status"] == "FAIL" and first["security"]["blocking"] == 1
    assert not first["verdict"]["approved"] and any("security [critical]" in r for r in first["verdict"]["reasons"])
    assert first["evaluation"]["checks"][5]["status"] == "FAIL"  # EvaluationEngine (shadow) agrees
    assert "SECURITY PRE-SCAN SIGNALS" in reviewer.calls[0]["messages"][0]["content"]
    assert state.status == "completed" and state.iteration == 2  # clean pre-scan on iteration 2


@needs_git
def test_unverified_signal_never_blocks_and_never_counts_as_pass(lab_home, monkeypatch):
    fake = FakeOllama([reply(signal(code_evidence="os.system(cmd)"))])
    monkeypatch.setattr(ollama_module, "request_json", fake)
    orch, reviewer = _orch(lab_home, replies=(RUNNER,), reviews=(APPROVE,))
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    first = state.iterations[0]
    assert state.status == "completed" and state.iteration == 1  # did not block
    assert first["security"]["blocking"] == 0 and first["precheck"]["unverified"] == 1
    assert not any(f["source"] == "ollama-precheck" for f in first["security"]["findings"])  # not a finding
    prompt = reviewer.calls[0]["messages"][0]["content"]
    assert "REJECTED (could not be anchored" in prompt and "advisory" in prompt  # kept for the Reviewer


@needs_git
def test_7_malformed_output_leaves_the_deterministic_scanners_in_charge(lab_home, monkeypatch):
    fake = FakeOllama(["{not json"])
    monkeypatch.setattr(ollama_module, "request_json", fake)
    orch, reviewer = _orch(lab_home, replies=(RUNNER,), reviews=(APPROVE,))
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    first = state.iterations[0]
    sources = {s["source"]: s["status"] for s in first["security"]["sources"]}
    assert sources["precheck"] == "UNAVAILABLE" and sources["static"] == "PASS"
    assert first["evaluation"]["checks"][5]["status"] == "PASS"  # other sources ran: no second logic, no block
    assert state.status == "completed" and "SECURITY PRE-SCAN" not in reviewer.calls[0]["messages"][0]["content"]


@needs_git
def test_ollama_absent_degrades(lab_home, monkeypatch):
    fake = FakeOllama([], error=ProviderUnavailableError("ollama: cannot reach", "ollama"))
    monkeypatch.setattr(ollama_module, "request_json", fake)
    orch, _ = _orch(lab_home, replies=(RUNNER,), reviews=(APPROVE,))
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    assert state.status == "completed" and state.iterations[0]["precheck"]["availability"] == "unavailable"


@needs_git
def test_disabled_changes_nothing(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={"MAX_ITERATIONS": "3"})
    reviewer = ScriptedLLM([APPROVE])
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([RUNNER])), reviewer=ReviewerAgent(reviewer),
                        out=lambda _: None)
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    first = state.iterations[0]
    assert "precheck" not in first and "precheck" not in {s["source"] for s in first["security"]["sources"]}
    assert "SECURITY PRE-SCAN" not in reviewer.calls[0]["messages"][0]["content"]


@needs_git
def test_not_run_when_security_review_is_off(lab_home, monkeypatch):
    fake = FakeOllama([reply(signal())])
    monkeypatch.setattr(ollama_module, "request_json", fake)
    orch, _ = _orch(lab_home, extra={"SECURITY_REVIEW": "off"}, replies=(RUNNER,), reviews=(APPROVE,))
    state = asyncio.run(orch.run("Command runner", use_planner=False))
    assert fake.sent == [] and "precheck" not in state.iterations[0]


def test_clean_reply_constant_is_valid():
    assert json.loads(CLEAN)["findings"] == []  # sanity: shared fixtures from test_severity still in place
