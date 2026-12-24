"""Security agent: LLM review of a phase's changes, grounded in evidence.

It must quote the vulnerable code for every finding; findings whose evidence
does not literally appear in the reviewed diff are discarded, so the agent
cannot invent vulnerabilities.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..errors import AgentOutputError
from ..security.scanner import CATEGORIES, Finding
from ..security.severity import SEVERITIES, normalize_severity
from .base import Agent, extract_json

SYSTEM_PROMPT = f"""You are the Security agent of AI Project Lab. You audit code changes for real, exploitable
security problems: exposed secrets or credentials, command injection, SQL/NoSQL injection, path traversal,
XSS, SSRF, insecure deserialization, broken authentication/authorization, dangerous permissions,
arbitrary code execution, dangerous dependencies and insecure configuration.

Strict rules:
- NEVER invent vulnerabilities. Report only problems you can prove from the diff.
- Every finding MUST include "evidence": an exact, verbatim excerpt (one line is enough) copied from the diff.
  Findings without verbatim evidence are discarded automatically.
- Static-analysis hints are provided; confirm or dismiss them, do not repeat them blindly.
- Test files and fixtures with dummy values are not vulnerabilities.
- Severity: critical = remotely exploitable / secret leak; high = exploitable with some conditions;
  medium = defense-in-depth gap; low = hardening suggestion.

Reply with ONLY one JSON object:
{{
  "summary": "short assessment",
  "findings": [
    {{"severity": "high", "category": "injection", "file": "app/db.py", "line": 12,
      "description": "what is wrong and how it can be exploited",
      "evidence": "verbatim code from the diff",
      "suggested_fix": "concrete fix"}}
  ]
}}
severity: {" | ".join(SEVERITIES)}
category: {" | ".join(CATEGORIES)}
"""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class SecurityInput:
    goal: str
    phase_brief: str
    diff: str
    static_findings: list[Finding] = field(default_factory=list)


@dataclass
class SecurityResult:
    summary: str
    findings: list[Finding] = field(default_factory=list)
    discarded: int = 0  # findings dropped for lack of verbatim evidence
    provider: str | None = None
    model: str | None = None


def parse_security(text: str, diff: str) -> SecurityResult:
    data = extract_json(text)
    raw = data.get("findings")
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise AgentOutputError('"findings" must be a list')
    haystack = _norm("\n".join(line[1:] if line[:1] in "+- " else line for line in diff.splitlines()))
    findings, discarded = [], 0
    for item in raw:
        if not isinstance(item, dict) or not item.get("description"):
            continue
        evidence = str(item.get("evidence") or "").strip().strip("`")
        if len(_norm(evidence)) < 4 or _norm(evidence) not in haystack:
            discarded += 1
            continue
        severity, original = normalize_severity(item.get("severity"))
        category = str(item.get("category", "other")).lower()
        line = item.get("line")
        file = str(item.get("file") or "").strip()
        findings.append(Finding(
            severity=severity, original_severity=original,
            category=category if category in CATEGORIES else "other",
            file=file or "-", line=line if isinstance(line, int) else 0,
            rule="llm-review", description=str(item["description"]), evidence=evidence[:200],
            suggested_fix=str(item.get("suggested_fix") or ""), source="security-agent",
            # Evidence was found in the diff, but without a file it cannot be located: report, never block.
            verified=bool(file and file != "-")))
    return SecurityResult(str(data.get("summary", "")), findings, discarded)


class SecurityAgent(Agent):
    name = "security"

    async def run(self, context: SecurityInput) -> SecurityResult:
        system = SYSTEM_PROMPT + (f"\nPROJECT SECURITY RULES\n{self.rules}\n" if self.rules else "")
        system += f"\n{self.guidance}\n" if self.guidance else ""
        hints = "\n".join(f"- [{f.severity}] {f.file}:{f.line} {f.rule}: {f.evidence}"
                          for f in context.static_findings[:30]) or "(none)"
        prompt = "\n\n".join([
            f"# GOAL\n{context.goal}",
            f"# CURRENT PHASE\n{context.phase_brief}" if context.phase_brief else "",
            f"# STATIC ANALYSIS HINTS\n{hints}",
            f"# DIFF TO AUDIT\n```diff\n{context.diff}\n```",
        ])
        result, response = await self._ask([{"role": "user", "content": prompt}], system,
                                           lambda text: parse_security(text, context.diff), json_mode=True)
        result.provider, result.model = response.provider, response.model
        return result
