"""A3: dependency audit (pip-audit / npm audit) and the four security sources."""

import asyncio
import json
import shutil

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.agents.security import SecurityAgent, parse_security
from ai_lab.config import load_settings
from ai_lab.errors import ConfigurationError
from ai_lab.evaluation import EvaluationEngine, EvaluationInput, Status
from ai_lab.execution import CommandPolicy, Sandbox, TerminalExecutor, Workspace
from ai_lab.execution.terminal import CommandResult
from ai_lab.orchestrator import Orchestrator
from ai_lab.security import blocking
from ai_lab.security.dependencies import (
    DependencyAuditor,
    parse_npm_audit,
    parse_pip_audit,
)

PIP_AUDIT_JSON = json.dumps({"dependencies": [
    {"name": "requests", "version": "2.19.0", "vulns": [{"id": "PYSEC-2018-28", "fix_versions": ["2.20.0"]}]},
    {"name": "idna", "version": "3.7", "vulns": []}], "fixes": []})
NPM_AUDIT_JSON = json.dumps({"vulnerabilities": {
    "lodash": {"name": "lodash", "severity": "high", "range": "<4.17.21",
               "via": [{"source": 1523, "title": "Prototype Pollution"}],
               "fixAvailable": {"name": "lodash", "version": "4.17.21"}},
    "minimist": {"name": "minimist", "severity": "low", "range": "<1.2.6", "via": [{"source": 1179}],
                 "fixAvailable": True}}, "metadata": {}})


def _workspace(tmp_path, files):
    ws = Workspace(tmp_path)
    for rel, content in files.items():
        ws.write_file(rel, content)
    return ws


class FakeTerminal:
    def __init__(self, outputs):
        self.outputs, self.commands = outputs, []

    def run(self, command, origin="agent", raw=False, timeout=None):
        self.commands.append((command, raw))
        return CommandResult(command, 1, self.outputs[command.split()[0]])


# ---------------------------------------------------------- parsing
def test_parsers():
    pip = parse_pip_audit("WARNING: something\n" + PIP_AUDIT_JSON)
    assert pip == [{"package": "requests", "version": "2.19.0", "id": "PYSEC-2018-28", "severity": "high",
                    "severity_source": "unknown (pip-audit gives none; assumed high)", "fix": "2.20.0"}]
    npm = {v["package"]: v for v in parse_npm_audit(NPM_AUDIT_JSON)}
    assert npm["lodash"]["severity"] == "high" and npm["lodash"]["fix"] == "lodash@4.17.21"
    assert npm["minimist"]["severity"] == "low"
    with pytest.raises(ValueError):
        parse_pip_audit("no json here")


# -------------------------------------------- tool absent / no network
def test_tool_absent_is_skipped_with_reason(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, {"requirements.txt": "requests==2.19.0\n"})
    monkeypatch.setattr(shutil, "which", lambda name, path=None: None)
    result = DependencyAuditor(ws, FakeTerminal({}), network_enabled=True).audit()
    assert result.status == "SKIPPED" and "pip-audit is not installed" in result.detail


def test_network_disabled_is_unavailable_and_runs_nothing(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, {"requirements.txt": "requests\n", "package.json": "{}", "package-lock.json": "{}"})
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    terminal = FakeTerminal({})
    result = DependencyAuditor(ws, terminal, network_enabled=False).audit()
    assert result.status == "UNAVAILABLE" and "DEP_AUDIT_NETWORK=true" in result.detail
    assert terminal.commands == []  # nothing executed without network permission


def test_no_manifest_and_missing_lockfile(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    empty = DependencyAuditor(_workspace(tmp_path / "a", {"main.py": "x=1\n"}), FakeTerminal({}), network_enabled=True)
    assert empty.audit().status == "SKIPPED"
    no_lock = DependencyAuditor(_workspace(tmp_path / "b", {"package.json": "{}"}), FakeTerminal({}), network_enabled=True)
    result = no_lock.audit()
    assert result.status == "UNAVAILABLE" and "package-lock.json" in result.detail


def test_policy_denial_is_unavailable_not_pass(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, {"requirements.txt": "requests\n"})
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root, network_enabled=False), Sandbox(), mode="autonomous")
    auditor = DependencyAuditor(ws, terminal, network_enabled=True)  # auditor allowed, policy still says ASK
    result = auditor.audit()
    assert result.status == "UNAVAILABLE" and "not approved" in result.detail


# ------------------------------------ threshold and baseline comparison
def test_threshold_and_preexisting(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, {"requirements.txt": "requests\n", "package.json": "{}", "package-lock.json": "{}"})
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    terminal = FakeTerminal({"pip-audit": PIP_AUDIT_JSON, "npm": NPM_AUDIT_JSON})
    auditor = DependencyAuditor(ws, terminal, network_enabled=True, min_severity="high")
    fresh = auditor.audit()
    assert fresh.status == "FAIL" and all(raw for _, raw in terminal.commands)  # RTK bypassed for JSON
    assert {f.description.split()[0] for f in fresh.findings} == {"requests", "lodash"}  # minimist is below "high"
    baseline = fresh.keys()
    again = auditor.audit(baseline)
    assert again.status == "PASS" and all(f.preexisting for f in again.findings)
    assert blocking(again.findings) == []  # preexisting vulnerabilities never block
    low = DependencyAuditor(ws, terminal, network_enabled=True, min_severity="low").audit()
    assert "minimist" in {f.description.split()[0] for f in low.findings}
    with pytest.raises(ConfigurationError):
        DependencyAuditor(ws, terminal, network_enabled=True, min_severity="severe")


# ----------------------------------------- AI findings without evidence
def test_ai_finding_without_file_is_unverified_and_not_blocking():
    diff = "+++ b/app.py\n+os.system(cmd)\n"
    reply = json.dumps({"summary": "s", "findings": [
        {"severity": "critical", "category": "command-execution", "file": "", "line": 1,
         "description": "shell", "evidence": "os.system(cmd)"}]})
    result = parse_security(reply, diff)
    assert len(result.findings) == 1 and result.findings[0].verified is False
    assert blocking(result.findings) == []
    engine = EvaluationEngine().evaluate(EvaluationInput(security={"findings": [result.findings[0].to_dict()]}))
    assert engine.check("security").status == Status.PASS


def test_engine_security_with_sources():
    failing_source = {"findings": [], "sources": [{"source": "dependencies", "status": "FAIL"},
                                                  {"source": "static", "status": "PASS"}]}
    check = EvaluationEngine().evaluate(EvaluationInput(security=failing_source)).check("security")
    assert check.status == Status.FAIL and "dependencies" in check.detail
    preexisting = {"findings": [{"severity": "critical", "evidence": "x==1: CVE", "preexisting": True}],
                   "sources": [{"source": "dependencies", "status": "PASS"}]}
    assert EvaluationEngine().evaluate(EvaluationInput(security=preexisting)).check("security").status == Status.PASS


# -------------------------------------------------- gate integration
DEV = """SUMMARY: api
<<<FILE: app.py
import os

KEY = os.environ.get("API_KEY", "")
FILE>>>
<<<FILE: test_app.py
import app

def test_key():
    assert app.KEY == "" or app.KEY
FILE>>>
<<<FILE: requirements.txt
requests==2.31.0
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})


@needs_git
def test_security_gate_reports_four_sources(settings):
    state = asyncio.run(Orchestrator(
        settings, developer=DeveloperAgent(ScriptedLLM([DEV])), reviewer=ReviewerAgent(ScriptedLLM([APPROVE])),
        security=SecurityAgent(ScriptedLLM([json.dumps({"summary": "fine", "findings": []})])),
        out=lambda _: None).run("config", use_planner=False))
    assert state.status == "completed", state.stop_reason
    sources = {s["source"]: s["status"] for s in state.iterations[0]["security"]["sources"]}
    assert set(sources) == {"static", "secrets", "dependencies", "ai"}
    assert sources["static"] == "PASS" and sources["secrets"] == "PASS" and sources["ai"] == "PASS"
    assert sources["dependencies"] in ("SKIPPED", "UNAVAILABLE")  # never PASS without running
    security_check = next(c for c in state.iterations[0]["evaluation"]["checks"] if c["name"] == "security")
    assert security_check["status"] == "PASS"


# --------------------------------------------- DEP_AUDIT_NETWORK flag
def test_dep_audit_network_allows_audits_but_never_installs(tmp_path):
    from ai_lab.execution.command_policy import Action
    policy = CommandPolicy(tmp_path, network_enabled=False, audit_network=True)
    for command in ("npm audit --json", "pip-audit -r requirements.txt -f json", "pnpm audit --json"):
        assert policy.evaluate(command).action == Action.ALLOW, command
    for command in ("npm install express", "npm ci", "pip install requests", "npm audit fix",
                    "pip-audit --fix -r requirements.txt"):
        assert policy.evaluate(command).action == Action.ASK, command  # installs still need NETWORK_ENABLED/approval


def test_dep_audit_network_default_is_off(lab_home, tmp_path):
    from ai_lab.execution.command_policy import Action
    assert load_settings(lab_home).dep_audit_network is False
    policy = CommandPolicy(tmp_path)  # defaults: no change of behaviour
    assert policy.evaluate("npm audit --json").action == Action.ASK
    assert policy.evaluate("npm install x").action == Action.ASK


def test_unknown_severity_is_configurable(tmp_path, monkeypatch):
    assert parse_pip_audit(PIP_AUDIT_JSON, "medium")[0]["severity"] == "medium"
    ws = _workspace(tmp_path, {"requirements.txt": "requests\n"})
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    terminal = FakeTerminal({"pip-audit": PIP_AUDIT_JSON})
    default = DependencyAuditor(ws, terminal, network_enabled=True).audit()
    assert default.status == "FAIL" and default.findings[0].severity == "high"  # default: treated as high
    lenient = DependencyAuditor(ws, terminal, network_enabled=True, unknown_severity="low").audit()
    assert lenient.status == "PASS" and lenient.findings == []  # below DEP_AUDIT_MIN_SEVERITY=high
    with pytest.raises(ConfigurationError):
        DependencyAuditor(ws, terminal, network_enabled=True, unknown_severity="whatever")


@needs_git
def test_final_report_includes_dependency_audit_and_never_ticks_skipped(settings):
    state = asyncio.run(Orchestrator(
        settings, developer=DeveloperAgent(ScriptedLLM([DEV])), reviewer=ReviewerAgent(ScriptedLLM([APPROVE])),
        security=SecurityAgent(ScriptedLLM([json.dumps({"summary": "fine", "findings": []})])),
        out=lambda _: None).run("config", use_planner=False))
    assert state.status == "completed"
    report = (settings.workspace / ".project" / "REPORT.md").read_text(encoding="utf-8")
    assert "## Dependency audit" in report and "python:" in report
    status = "SKIPPED" if "SKIPPED" in report.split("## Dependency audit")[1] else "UNAVAILABLE"
    assert f"**{status}**" in report  # never reported as PASS without running
    assert "- [ ] Dependency audit ran with no new critical/high vulnerabilities" in report


def test_report_ticks_dependency_audit_only_on_pass(tmp_path):
    from ai_lab.orchestrator import RunState
    from ai_lab.planning import ProjectArtifacts, Roadmap
    arts = ProjectArtifacts(Workspace(tmp_path))
    roadmap = Roadmap.single_phase("g")
    state = RunState(run_id="r", goal="g", mode="autonomous")
    arts.write_report(roadmap, state, {"passed": True, "commands": ["pytest"]}, [], ["abc x"],
                      dependency={"status": "PASS", "detail": "python: PASS - 0 vulnerability(ies)",
                                  "audits": [{"ecosystem": "python", "status": "PASS", "detail": "0", "command": "pip-audit"}],
                                  "findings": []})
    text = (tmp_path / ".project" / "REPORT.md").read_text(encoding="utf-8")
    assert "- [x] Dependency audit ran with no new critical/high vulnerabilities" in text and "`pip-audit`" in text


# ------------------------------------- V4 regression: cut report = never PASS
BIG_PIP_AUDIT = json.dumps({"dependencies": [
    {"name": "requests", "version": "2.19.1", "vulns": [
        {"id": f"PYSEC-{i}", "fix_versions": ["2.31.0"], "description": "x" * 600} for i in range(40)]},
    {"name": "certifi", "version": "2026.7.22", "vulns": []}], "fixes": []})


def test_a_cut_report_is_unreadable_never_zero_vulnerabilities(tmp_path, monkeypatch):
    """Real bug found in V4: a 20k-char clip cut pip-audit's JSON and an inner fragment read as 0 vulns (PASS)."""
    from ai_lab.execution.terminal import _clip_output
    clipped = _clip_output("Found 40 known vulnerabilities in 1 package\n" + BIG_PIP_AUDIT)
    assert len(clipped) < len(BIG_PIP_AUDIT)
    with pytest.raises(ValueError):
        parse_pip_audit(clipped)
    with pytest.raises(ValueError):
        parse_pip_audit('{"id": "PYSEC-1", "fix_versions": ["2.0"]}')  # a fragment without "dependencies"
    with pytest.raises(ValueError):
        parse_npm_audit('{"metadata": {}}')
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    ws = _workspace(tmp_path, {"requirements.txt": "requests==2.19.1\n"})
    result = DependencyAuditor(ws, FakeTerminal({"pip-audit": clipped}), network_enabled=True).audit()
    assert result.status == "UNAVAILABLE" and "unreadable output" in result.detail


def test_raw_terminal_output_is_not_clipped(tmp_path):
    ws = Workspace(tmp_path)
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root), Sandbox(), mode="autonomous")
    script = "python -c \"print('{' + 'x' * 60000 + '}')\""
    raw = terminal.run(script, raw=True)
    plain = terminal.run(script)
    assert len(raw.output) == 60002 and "chars omitted" not in raw.output
    assert "chars omitted" in plain.output and len(plain.output) < 21000  # normal output: unchanged behaviour
    full = parse_pip_audit(BIG_PIP_AUDIT)
    assert len(full) == 40


def test_npm_audit_long_report_is_read_whole_and_a_cut_one_is_unavailable(tmp_path, monkeypatch):
    """npm audit goes through the same raw terminal path as pip-audit: same guarantees."""
    from ai_lab.execution.terminal import _clip_output
    big = json.dumps({"vulnerabilities": {f"pkg{i}": {
        "name": f"pkg{i}", "severity": "high", "range": "<1.0.0", "via": [{"source": i, "title": "x" * 500}],
        "fixAvailable": True} for i in range(60)}, "metadata": {}})
    assert len(big) > 20000
    assert len(parse_npm_audit(big)) == 60  # long, complete report: read whole
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}")
    ws = _workspace(tmp_path, {"package.json": "{}", "package-lock.json": "{}"})
    full = DependencyAuditor(ws, FakeTerminal({"npm": big}), network_enabled=True).audit()
    assert full.status == "FAIL" and len(full.findings) == 60
    cut = DependencyAuditor(ws, FakeTerminal({"npm": _clip_output(big)}), network_enabled=True).audit()
    assert cut.status == "UNAVAILABLE" and "unreadable output" in cut.detail  # never PASS
