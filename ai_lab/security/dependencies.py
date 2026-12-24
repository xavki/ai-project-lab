"""Dependency audit: pip-audit (Python) and npm audit (Node).

Never reports PASS without having run:
- tool not installed           -> SKIPPED (with the reason)
- network not allowed          -> UNAVAILABLE (nothing is executed; NETWORK_ENABLED=false)
- no manifest / no lockfile    -> SKIPPED / UNAVAILABLE (with the reason)
- tool failed / unreadable     -> UNAVAILABLE
Findings below DEP_AUDIT_MIN_SEVERITY are ignored. Vulnerabilities already
present in the phase baseline are marked `preexisting` and are not blocking.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from ..errors import AILabError
from ..execution.sandbox import find_tool
from ..execution.terminal import TerminalExecutor
from ..execution.workspace import Workspace
from .scanner import Finding

SEVERITY_ORDER = {"info": 0, "low": 1, "moderate": 2, "medium": 2, "high": 3, "critical": 4}
TO_FINDING_SEVERITY = {"info": "low", "low": "low", "moderate": "medium", "medium": "medium", "high": "high",
                       "critical": "critical"}


@dataclass
class EcosystemAudit:
    ecosystem: str  # python | node
    status: str     # PASS | FAIL | SKIPPED | UNAVAILABLE
    detail: str
    command: str | None = None
    vulnerabilities: list[dict] = field(default_factory=list)  # {package, version, id, severity, fix}


@dataclass
class DependencyAuditResult:
    status: str
    detail: str
    audits: list[EcosystemAudit] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def keys(self) -> list[str]:
        return sorted({f"{a.ecosystem}:{v['package']}:{v['id']}" for a in self.audits for v in a.vulnerabilities})

    def to_dict(self) -> dict:
        return {"status": self.status, "detail": self.detail,
                "audits": [a.__dict__ for a in self.audits], "findings": [f.to_dict() for f in self.findings]}


def _json_payload(output: str, required_key: str) -> dict:
    """The tool's JSON report: the first JSON object that has `required_key` at its top level.
    Tools print warnings around the JSON. A fragment of a cut or malformed report never qualifies:
    reading it as "no vulnerabilities" would be a silent false PASS."""
    decoder = json.JSONDecoder()
    for i, ch in enumerate(output):
        if ch == "{":
            try:
                data = decoder.raw_decode(output[i:])[0]
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and required_key in data:
                return data
    raise ValueError(f"no complete JSON report with '{required_key}' in the tool output")


def parse_pip_audit(output: str, unknown_severity: str = "high") -> list[dict]:
    deps = _json_payload(output, "dependencies")["dependencies"]
    if not isinstance(deps, list):
        raise TypeError("pip-audit report: 'dependencies' is not a list")
    vulns = []
    for dep in deps:
        for v in dep.get("vulns") or []:
            vulns.append({"package": dep.get("name"), "version": dep.get("version"), "id": v.get("id"),
                          # pip-audit does not report severity: DEP_AUDIT_UNKNOWN_SEVERITY decides (default high).
                          "severity": unknown_severity,
                          "severity_source": f"unknown (pip-audit gives none; assumed {unknown_severity})",
                          "fix": ", ".join(v.get("fix_versions") or []) or None})
    return vulns


def parse_npm_audit(output: str) -> list[dict]:
    data = _json_payload(output, "vulnerabilities")
    vulns = []
    for name, info in (data["vulnerabilities"] or {}).items():
        via = [v for v in info.get("via") or [] if isinstance(v, dict)]
        ids = [str(v.get("source") or v.get("url") or v.get("title")) for v in via] or ["transitive"]
        fix = info.get("fixAvailable")
        vulns.append({"package": name, "version": info.get("range"), "id": ",".join(ids)[:120],
                      "severity": str(info.get("severity", "low")).lower(), "severity_source": "npm",
                      "fix": f"{fix.get('name')}@{fix.get('version')}" if isinstance(fix, dict) else bool(fix)})
    return vulns


class DependencyAuditor:
    def __init__(self, workspace: Workspace, terminal: TerminalExecutor, *, network_enabled: bool,
                 min_severity: str = "high", unknown_severity: str = "high"):
        self.workspace = workspace
        self.terminal = terminal
        self.network_enabled = network_enabled
        if min_severity.lower() not in SEVERITY_ORDER:
            from ..errors import ConfigurationError
            raise ConfigurationError(f"DEP_AUDIT_MIN_SEVERITY must be one of {list(SEVERITY_ORDER)}")
        self.min_severity = min_severity.lower()
        if unknown_severity.lower() not in SEVERITY_ORDER:
            from ..errors import ConfigurationError
            raise ConfigurationError(f"DEP_AUDIT_UNKNOWN_SEVERITY must be one of {list(SEVERITY_ORDER)}")
        self.unknown_severity = unknown_severity.lower()

    def manifests(self) -> dict[str, list[str]]:
        files = set(self.workspace.list_files())
        found: dict[str, list[str]] = {}
        python = sorted(f for f in files if "/" not in f and f.startswith("requirements") and f.endswith(".txt"))
        if "pyproject.toml" in files and "[project]" in (self.workspace.read_file("pyproject.toml") or ""):
            python.append("pyproject.toml")
        if python:
            found["python"] = python
        if "package.json" in files:
            found["node"] = ["package.json"] + [f for f in ("package-lock.json",) if f in files]
        return found

    def audit(self, baseline: list[str] | None = None) -> DependencyAuditResult:
        manifests = self.manifests()
        if not manifests:
            return DependencyAuditResult("SKIPPED", "no dependency manifests (requirements*.txt, pyproject, package.json)")
        audits = []
        if "python" in manifests:
            audits.append(self._python(manifests["python"]))
        if "node" in manifests:
            audits.append(self._node(manifests["node"]))
        findings = self._findings(audits, set(baseline or []))
        statuses = {a.status for a in audits}
        if any(not f.preexisting for f in findings):
            status = "FAIL"  # new vulnerability at/above DEP_AUDIT_MIN_SEVERITY introduced in this phase
        elif statuses & {"PASS", "FAIL"}:
            status = "PASS"  # audited: nothing, or only preexisting vulnerabilities
        elif "UNAVAILABLE" in statuses:
            status = "UNAVAILABLE"
        else:
            status = "SKIPPED"
        detail = "; ".join(f"{a.ecosystem}: {a.status} - {a.detail}" for a in audits)
        return DependencyAuditResult(status, detail, audits, findings)

    # ---------------------------------------------------------- ecosystems
    def _run(self, ecosystem: str, tool: str, command: str, parser) -> EcosystemAudit:
        if not find_tool(tool):
            return EcosystemAudit(ecosystem, "SKIPPED", f"{tool} is not installed", command)
        if not self.network_enabled:
            return EcosystemAudit(ecosystem, "UNAVAILABLE", "needs network access to the vulnerability database: "
                                  "set DEP_AUDIT_NETWORK=true (does not allow installing packages)", command)
        try:
            result = self.terminal.run(command, origin="dependency-audit", raw=True)
        except AILabError as exc:
            return EcosystemAudit(ecosystem, "UNAVAILABLE", f"not run: {exc}", command)
        if result.timed_out:
            return EcosystemAudit(ecosystem, "UNAVAILABLE", "timed out", command)
        try:
            vulns = parser(result.output)
        except (ValueError, AttributeError, TypeError) as exc:
            return EcosystemAudit(ecosystem, "UNAVAILABLE", f"unreadable output (exit {result.exit_code}): {exc}",
                                  command)
        kept = [v for v in vulns if SEVERITY_ORDER.get(v["severity"], 3) >= SEVERITY_ORDER[self.min_severity]]
        ignored = len(vulns) - len(kept)
        detail = f"{len(kept)} vulnerability(ies) >= {self.min_severity}" + (f", {ignored} below threshold" if ignored else "")
        return EcosystemAudit(ecosystem, "FAIL" if kept else "PASS", detail, command, kept)

    def _python(self, manifests: list[str]) -> EcosystemAudit:
        reqs = [m for m in manifests if m.startswith("requirements")]
        target = f"-r {reqs[0]}" if reqs else "."
        return self._run("python", "pip-audit", f"pip-audit {target} -f json --progress-spinner off",
                         lambda out: parse_pip_audit(out, self.unknown_severity))

    def _node(self, manifests: list[str]) -> EcosystemAudit:
        if "package-lock.json" not in manifests:
            return EcosystemAudit("node", "UNAVAILABLE", "npm audit needs package-lock.json (run npm install first)",
                                  "npm audit --json")
        return self._run("node", "npm", "npm audit --json", parse_npm_audit)

    @staticmethod
    def _findings(audits: list[EcosystemAudit], baseline: set[str]) -> list[Finding]:
        findings = []
        for a in audits:
            manifest = "requirements/pyproject" if a.ecosystem == "python" else "package.json"
            for v in a.vulnerabilities:
                key = f"{a.ecosystem}:{v['package']}:{v['id']}"
                findings.append(Finding(
                    severity=TO_FINDING_SEVERITY.get(v["severity"], "high"), category="dependency", file=manifest,
                    line=0, rule=f"dep-audit:{a.ecosystem}",
                    description=f"{v['package']} {v.get('version') or ''} has {v['id']}"
                                + (" (already present before this phase)" if key in baseline else ""),
                    evidence=f"{v['package']}=={v.get('version')}: {v['id']}",
                    suggested_fix=f"upgrade to {v['fix']}" if v.get("fix") and v["fix"] is not True else
                                  "upgrade or replace the dependency",
                    source="dependency-audit", preexisting=key in baseline))
        return findings
