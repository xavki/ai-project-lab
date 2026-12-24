"""Reviewer agent: independent, read-only, always returns structured JSON."""

from __future__ import annotations

import unicodedata
from dataclasses import asdict, dataclass, field

from ..errors import AgentOutputError
from ..security.severity import SEVERITIES, normalize_severity
from .base import Agent, extract_json

CATEGORIES = ("bug", "security", "architecture", "performance", "tests", "maintainability",
              "style", "documentation", "requirements")

SYSTEM_PROMPT = f"""You are the Reviewer agent of AI Project Lab. You independently review work produced by a
separate Developer agent. You never write or modify code; you judge it.

Judge the change against: the goal and its requirements, the test results, correctness, security,
architecture and maintainability. Only report issues you can point to in the diff or the test output.
Do not invent problems. Style nits alone are never a reason to reject.

Set "approved": true only if the goal is met for this stage, tests pass and meaningfully cover the main
behaviour, there are no critical or high severity issues, and every acceptance criterion of the current
phase is met. "score" (0-10) is secondary information.

If the phase lists acceptance criteria, assess EACH one in "criteria" with concrete evidence (a test name,
a file/function, or test output). Mark "met": false when there is no evidence. Each criterion is listed
as "- [id] text": copy its id EXACTLY into "id" (the id identifies it; the text is optional).

Reply with ONLY one JSON object, no markdown fences, exactly this shape:
{{
  "review_schema_version": 2,
  "approved": false,
  "score": 7,
  "summary": "short overall assessment",
  "issues": [
    {{"severity": "high", "category": "bug", "file": "src/app.py", "line": 42,
      "description": "what is wrong", "suggested_fix": "how to fix it"}}
  ],
  "tests": {{"passed": true, "failed": [], "missing": ["behaviour that has no test"]}},
  "criteria": [{{"id": "phase-01-c01", "met": true, "evidence": "test_x in tests/test_y.py"}}]
}}
severity: {" | ".join(SEVERITIES)}
category: {" | ".join(CATEGORIES)}
"""


@dataclass
class ReviewIssue:
    severity: str
    category: str
    description: str
    file: str | None = None
    line: int | None = None
    suggested_fix: str | None = None
    original_severity: str | None = None  # raw model value when severity == "invalid"


@dataclass
class ReviewResult:
    approved: bool
    score: int | None
    summary: str
    issues: list[ReviewIssue] = field(default_factory=list)
    tests: dict = field(default_factory=dict)
    provider: str | None = None
    model: str | None = None
    # [{"id", "criterion", "met": True|False|None, "evidence"}]; "id" and "criterion" may be "" (legacy / v2)
    criteria: list[dict] = field(default_factory=list)
    schema_version: int | str | None = None  # review_schema_version as sent; None = legacy reply

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def unmet_criteria(self) -> list[str]:
        return [" ".join(filter(None, (f"[{c['id']}]" if c.get("id") else "", c.get("criterion")))) or "?"
                for c in self.criteria if c.get("met") is False]

    @classmethod
    def from_dict(cls, data: dict) -> ReviewResult:
        issues = [ReviewIssue(**i) for i in data.get("issues", [])]
        return cls(data["approved"], data.get("score"), data.get("summary", ""), issues, data.get("tests", {}),
                   data.get("provider"), data.get("model"), data.get("criteria", []), data.get("schema_version"))


_MET = {"true": True, "yes": True, "si": True, "false": False, "no": False}


def normalize_met(value: object) -> bool | None:
    """true/yes/sí/si -> True, false/no -> False (any case, with or without accent). Anything else -> None:
    "not determined" - never a silent False and never a True."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").strip().lower()
        return _MET.get(folded)
    return None


def parse_review(text: str) -> ReviewResult:
    data = extract_json(text)
    approved = data.get("approved")
    if isinstance(approved, str) and approved.lower() in ("true", "false"):
        approved = approved.lower() == "true"
    if not isinstance(approved, bool):
        raise AgentOutputError('"approved" must be true or false')
    score = data.get("score")
    try:
        score = max(0, min(10, int(round(float(score))))) if score is not None else None
    except (TypeError, ValueError):
        score = None
    issues = []
    for raw in data.get("issues") or []:
        if not isinstance(raw, dict) or not raw.get("description"):
            continue
        severity, original = normalize_severity(raw.get("severity"))
        category = str(raw.get("category", "maintainability")).lower()
        line = raw.get("line")
        issues.append(ReviewIssue(
            severity=severity, original_severity=original,
            category=category if category in CATEGORIES else "maintainability",
            description=str(raw["description"]),
            file=str(raw["file"]) if raw.get("file") else None,
            line=line if isinstance(line, int) else None,
            suggested_fix=str(raw["suggested_fix"]) if raw.get("suggested_fix") else None,
        ))
    tests = data.get("tests") if isinstance(data.get("tests"), dict) else {}
    criteria = []
    for c in data.get("criteria") or []:
        if isinstance(c, dict) and (c.get("criterion") or c.get("id")):
            met = normalize_met(c.get("met"))
            item = {"id": str(c.get("id") or "").strip(), "criterion": str(c.get("criterion") or ""), "met": met,
                    "evidence": str(c.get("evidence") or "")}
            if met is None:  # keep what the model said, so the report can show why it is undetermined
                item["met_raw"] = c.get("met")
            criteria.append(item)
    version = data.get("review_schema_version")
    if isinstance(version, str) and version.strip().isdigit():
        version = int(version)
    return ReviewResult(approved, score, str(data.get("summary", "")), issues, tests, criteria=criteria,
                        schema_version=version if isinstance(version, int | str) else None)


@dataclass
class ReviewInput:
    goal: str
    diff: str
    test_summary: str
    test_output: str
    files: list[str]
    phase_brief: str = ""
    security_signals: str = ""  # OLLAMA_SECURITY_PRECHECK_ENABLED: advisory, untrusted pre-scan signals


class ReviewerAgent(Agent):
    name = "reviewer"

    async def run(self, context: ReviewInput) -> ReviewResult:
        system = SYSTEM_PROMPT + (f"\nPROJECT RULES the code must follow\n{self.rules}\n" if self.rules else "")
        system += f"\n{self.guidance}\n" if self.guidance else ""
        prompt = "\n\n".join([
            f"# OVERALL GOAL\n{context.goal}",
            *([f"# CURRENT PHASE (judge only this phase; later phases are out of scope)\n{context.phase_brief}"]
              if context.phase_brief else []),
            f"# TEST RESULTS\n{context.test_summary}\n```\n{context.test_output[-4000:]}\n```",
            *([context.security_signals] if context.security_signals else []),
            "# PROJECT FILES\n" + "\n".join(context.files[:300]),
            f"# DIFF (changes made in this phase)\n```diff\n{context.diff}\n```",
        ])
        result, response = await self._ask([{"role": "user", "content": prompt}], system, parse_review, json_mode=True)
        result.provider, result.model = response.provider, response.model
        return result
