"""EvaluationEngine: explicit, per-check decision for an iteration.

Every check returns exactly one status:
    PASS | FAIL | SKIPPED (not applicable / not configured) | UNAVAILABLE (could not be determined)

SKIPPED and UNAVAILABLE are never counted as PASS. Which checks block, and
whether a blocking check may be SKIPPED/UNAVAILABLE, is configuration.
The reviewer's numeric score is informative only.

With EVALUATION_ENGINE_ENABLED=false (default) the engine runs in *shadow*
mode: the report is computed, persisted and shown, but the legacy evaluator
still makes the decision.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from ..security.severity import INVALID
from .criteria import match_criteria

CHECKS = ("requirements", "tests", "lint", "typecheck", "review", "security", "git", "verification")
DEFAULT_BLOCKING = ("requirements", "tests", "review", "security")
# Blocking checks allowed to end SKIPPED/UNAVAILABLE by default (still shown in the report).
# "security" must never be here: a finding with an unrecognized severity would then pass silently.
DEFAULT_ALLOW_UNVERIFIED = ("requirements",)
BLOCKING_SEVERITIES = ("critical", "high")


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass
class CheckResult:
    name: str
    status: Status
    detail: str = ""
    blocking: bool = False
    items: list[dict] = field(default_factory=list)  # per-criterion / per-source breakdown

    def to_dict(self) -> dict:
        data = asdict(self)
        data["status"] = self.status.value
        return data


@dataclass
class EvaluationReport:
    passed: bool
    checks: list[CheckResult]
    reasons: list[str] = field(default_factory=list)
    unverified_blocking: list[str] = field(default_factory=list)  # blocking checks tolerated as SKIPPED/UNAVAILABLE
    score: int | None = None  # informative only
    mode: str = "shadow"  # "shadow" (legacy decides) | "active" (this report decides)

    @property
    def status(self) -> Status:
        return Status.PASS if self.passed else Status.FAIL

    def check(self, name: str) -> CheckResult:
        return next(c for c in self.checks if c.name == name)

    def to_dict(self) -> dict:
        return {"status": self.status.value, "passed": self.passed, "mode": self.mode, "score": self.score,
                "reasons": self.reasons, "unverified_blocking": self.unverified_blocking,
                "checks": [c.to_dict() for c in self.checks]}

    def summary(self) -> str:
        parts = [f"{c.name}={c.status.value}{'*' if c.blocking else ''}" for c in self.checks]
        return f"{self.status.value} ({self.mode}) " + " ".join(parts)


@dataclass
class EvaluationPolicy:
    blocking: tuple[str, ...] = DEFAULT_BLOCKING
    allow_unverified: tuple[str, ...] = DEFAULT_ALLOW_UNVERIFIED

    @classmethod
    def from_settings(cls, settings: Any) -> EvaluationPolicy:
        def parse(key: str, default: tuple[str, ...]) -> tuple[str, ...]:
            env = getattr(settings, "_env", {})
            if key not in env:  # an explicitly empty value means "none", not "default"
                return default
            raw = env[key] or ""
            names = tuple(n.strip().lower() for n in raw.split(",") if n.strip())
            unknown = [n for n in names if n not in CHECKS]
            if unknown:
                from ..errors import ConfigurationError
                raise ConfigurationError(f"{key}: unknown check(s) {unknown}; valid: {', '.join(CHECKS)}")
            return names

        blocking = parse("EVAL_BLOCKING", DEFAULT_BLOCKING)
        if getattr(settings, "checks_blocking", False):  # legacy flag: lint/typecheck become gates
            blocking = tuple(dict.fromkeys((*blocking, "lint", "typecheck")))
        allow = parse("EVAL_ALLOW_UNVERIFIED", DEFAULT_ALLOW_UNVERIFIED)
        # Checks the user switched off on purpose are tolerated (and still listed as unverified).
        if not getattr(settings, "require_tests", True):
            allow = tuple(dict.fromkeys((*allow, "tests")))
        if getattr(settings, "security_review", "phase") == "off":
            allow = tuple(dict.fromkeys((*allow, "security")))
        return cls(blocking, allow)


@dataclass
class EvaluationInput:
    """Everything the engine looks at. Plain data so it is easy to test and to persist."""
    tests: dict | None = None             # TestReport.to_dict()
    review: dict | None = None            # ReviewResult.to_dict(); None = review not run
    acceptance_criteria: list = field(default_factory=list)  # {"id", "text"} dicts (or plain strings: legacy)
    security: dict | None = None          # security gate info; None = gate not run
    security_enabled: bool = True
    commit: str | None = None
    auto_commit_mode: str = "checkpoint"
    git_available: bool = True
    phase_changed_files: int | None = None  # None = unknown
    dry_run: bool = False
    unresolved_patches: list[str] = field(default_factory=list)  # failed after retry + fallback
    review_unavailable: str = ""          # the reviewer could not give a verdict (provider down / unusable reply)


# Sources whose absence makes the security result incomplete (UNAVAILABLE, never PASS). Not required: the
# dependency audit (UNAVAILABLE by configuration without network) and the advisory Ollama pre-scan.
REQUIRED_SECURITY_SOURCES = ("static", "secrets", "ai")


def unavailable_sources(security: dict | None) -> list[str]:
    """Required security sources that could not run (an AI agent that is not configured is SKIPPED, not missing).
    A source that ran but returned findings with an unrecognized severity is not "missing": those keep their own
    rule (UNAVAILABLE, never PASS; continuing needs the explicit EVAL_ALLOW_UNVERIFIED policy)."""
    return [s["source"] for s in (security or {}).get("sources") or []
            if s.get("source") in REQUIRED_SECURITY_SOURCES and s.get("status") == Status.UNAVAILABLE.value
            and not s.get("invalid")]


class EvaluationEngine:
    def __init__(self, policy: EvaluationPolicy | None = None, *, active: bool = False):
        self.policy = policy or EvaluationPolicy()
        self.active = active

    def evaluate(self, data: EvaluationInput) -> EvaluationReport:
        checks = [
            self._requirements(data), self._tests(data),
            self._tool_check(data, "lint", "lint:"), self._tool_check(data, "typecheck", "typecheck:"),
            self._review(data), self._security(data), self._git(data), self._verification(data),
        ]
        reasons, unverified = [], []
        if data.unresolved_patches:  # always blocking: the change under evaluation was never applied
            reasons.append(f"unresolved patch(es): {', '.join(data.unresolved_patches)}")
        for check in checks:
            check.blocking = check.name in self.policy.blocking
            if not check.blocking:
                continue
            if check.status == Status.FAIL:
                reasons.append(f"{check.name}: {check.detail}")
            elif check.status in (Status.SKIPPED, Status.UNAVAILABLE):
                if check.name in self.policy.allow_unverified:
                    unverified.append(f"{check.name}={check.status.value}")
                else:
                    reasons.append(f"{check.name} is {check.status.value} (not allowed for a blocking check): "
                                   f"{check.detail}")
        score = (data.review or {}).get("score")
        return EvaluationReport(passed=not reasons, checks=checks, reasons=reasons, unverified_blocking=unverified,
                                score=score if isinstance(score, int) else None,
                                mode="active" if self.active else "shadow")

    # ------------------------------------------------------------- checks
    @staticmethod
    def _requirements(d: EvaluationInput) -> CheckResult:
        if not d.acceptance_criteria:
            return CheckResult("requirements", Status.SKIPPED, "phase has no acceptance criteria")
        if d.review is None:
            return CheckResult("requirements", Status.UNAVAILABLE, "no review: criteria were not assessed")
        matched, notes = match_criteria(d.acceptance_criteria, d.review)
        items = []
        for m in matched:
            c, criterion = m["assessment"], m["criterion"]
            evidence = str((c or {}).get("evidence") or "").strip()
            if c is None:  # no match by id nor by normalized text: never PASS
                status, why = Status.UNAVAILABLE, "not assessed by the reviewer (no match by id or text)"
            elif c.get("met") is False:
                status, why = Status.FAIL, "reviewer marked it as not met"
            elif c.get("met") is not True:  # unrecognized value: undetermined, never PASS and never a silent FAIL
                status, why = Status.UNAVAILABLE, f"'met' value not recognized: {c.get('met_raw', c.get('met'))!r}"
            elif not evidence:
                status, why = Status.UNAVAILABLE, "marked met without evidence"
            else:
                status, why = Status.PASS, evidence
            items.append({"id": m["id"], "criterion": criterion, "status": status.value, "evidence": why,
                          "matched_by": m["matched_by"]})
        # Criteria the reviewer added but the phase does not list are informative only.
        statuses = {i["status"] for i in items}
        note = f" [{'; '.join(notes)}]" if notes else ""
        if Status.FAIL.value in statuses:
            failed = [i["id"] or i["criterion"] for i in items if i["status"] == Status.FAIL.value]
            return CheckResult("requirements", Status.FAIL, "not met: " + "; ".join(failed) + note, items=items)
        if Status.UNAVAILABLE.value in statuses:
            n = sum(i["status"] == Status.UNAVAILABLE.value for i in items)
            return CheckResult("requirements", Status.UNAVAILABLE, f"{n} criterion(s) without evidence{note}",
                               items=items)
        return CheckResult("requirements", Status.PASS, f"{len(items)} criterion(s) met with evidence{note}",
                           items=items)

    @staticmethod
    def _tests(d: EvaluationInput) -> CheckResult:
        if d.dry_run:
            return CheckResult("tests", Status.SKIPPED, "dry-run")
        if d.tests is None:
            return CheckResult("tests", Status.UNAVAILABLE, "tests were not run")
        passed = d.tests.get("passed")
        failures = d.tests.get("failures") or []
        commands = ", ".join(d.tests.get("commands") or []) or "-"
        if passed is None:
            return CheckResult("tests", Status.SKIPPED, "no automated tests found")
        if passed:
            return CheckResult("tests", Status.PASS, f"passed via {commands}")
        if failures and all("could not run" in f for f in failures):
            return CheckResult("tests", Status.UNAVAILABLE, "; ".join(failures)[:300])
        return CheckResult("tests", Status.FAIL, f"{len(failures)} failure(s) via {commands}",
                           items=[{"failure": f} for f in failures[:20]])

    @staticmethod
    def _tool_check(d: EvaluationInput, name: str, prefix: str) -> CheckResult:
        if d.dry_run:
            return CheckResult(name, Status.SKIPPED, "dry-run")
        runs = [c for c in (d.tests or {}).get("checks") or [] if str(c.get("name", "")).startswith(prefix)]
        if not runs:
            return CheckResult(name, Status.SKIPPED, f"no {name} tool installed and configured for this project")
        items = [{"tool": c["name"], "status": ("PASS" if c.get("passed") else "FAIL" if c.get("passed") is False
                                                else "UNAVAILABLE")} for c in runs]
        if any(c.get("passed") is False for c in runs):
            return CheckResult(name, Status.FAIL, ", ".join(c["name"] for c in runs if c.get("passed") is False),
                               items=items)
        if any(c.get("passed") is None for c in runs):
            return CheckResult(name, Status.UNAVAILABLE, "tool could not run", items=items)
        return CheckResult(name, Status.PASS, ", ".join(c["name"] for c in runs), items=items)

    @staticmethod
    def _review(d: EvaluationInput) -> CheckResult:
        if d.review is None and d.review_unavailable:  # never PASS, never silently skipped
            return CheckResult("review", Status.UNAVAILABLE, f"reviewer unavailable: {d.review_unavailable}")
        if d.review is None:
            return CheckResult("review", Status.SKIPPED, "review not run (earlier blocking check failed)")
        critical = [i for i in d.review.get("issues") or []
                    if i.get("severity") == "critical" or (i.get("severity") == "high" and i.get("category") == "security")]
        if not d.review.get("approved"):
            return CheckResult("review", Status.FAIL, d.review.get("summary") or "reviewer did not approve")
        if critical:
            return CheckResult("review", Status.FAIL, f"approved but {len(critical)} critical/high-security issue(s)",
                               items=critical)
        invalid = [i for i in d.review.get("issues") or [] if i.get("severity") == INVALID]
        if invalid:  # could be critical: never PASS until its severity is known
            return CheckResult("review", Status.UNAVAILABLE, f"approved, but {len(invalid)} issue(s) with an unrecognized "
                               f"severity: {_originals(invalid)}", items=invalid)
        return CheckResult("review", Status.PASS, d.review.get("summary") or "approved")

    @staticmethod
    def _security(d: EvaluationInput) -> CheckResult:
        if not d.security_enabled:
            return CheckResult("security", Status.SKIPPED, "SECURITY_REVIEW=off")
        if d.security is None:
            return CheckResult("security", Status.SKIPPED, "security gate not run (earlier blocking check failed)")
        findings = d.security.get("findings") or []
        sources = d.security.get("sources") or []
        # Only verified findings with evidence that were introduced in this phase can block.
        blocking = [f for f in findings if f.get("severity") in BLOCKING_SEVERITIES and f.get("evidence")
                    and f.get("verified", True) and not f.get("preexisting", False)]
        failed_sources = [s["source"] for s in sources if s.get("status") == Status.FAIL.value]
        if blocking or failed_sources:
            detail = f"{len(blocking)} critical/high finding(s) with evidence"
            if failed_sources:
                detail += f"; failing source(s): {', '.join(failed_sources)}"
            return CheckResult("security", Status.FAIL, detail, items=sources or blocking)
        invalid = [f for f in findings if f.get("severity") == INVALID]
        if invalid:  # kept and shown, never downgraded, never PASS
            return CheckResult("security", Status.UNAVAILABLE, f"{len(invalid)} finding(s) with an unrecognized "
                               f"severity (not verified): {_originals(invalid)}", items=invalid)
        if sources and all(s.get("status") in (Status.SKIPPED.value, Status.UNAVAILABLE.value) for s in sources):
            return CheckResult("security", Status.UNAVAILABLE, "no security source could run", items=sources)
        missing = unavailable_sources(d.security)
        if missing:  # a required source could not run: the result is incomplete, never PASS
            return CheckResult("security", Status.UNAVAILABLE, f"required security source(s) unavailable: "
                               f"{', '.join(missing)}", items=sources)
        return CheckResult("security", Status.PASS, f"{len(findings)} non-blocking finding(s)", items=sources)

    @staticmethod
    def _git(d: EvaluationInput) -> CheckResult:
        if d.dry_run:
            return CheckResult("git", Status.SKIPPED, "dry-run")
        if not d.git_available:
            return CheckResult("git", Status.UNAVAILABLE, "no git repository")
        if d.auto_commit_mode in ("disabled", "final"):
            return CheckResult("git", Status.SKIPPED, f"AUTO_COMMIT_MODE={d.auto_commit_mode}")
        if d.commit:
            return CheckResult("git", Status.PASS, f"checkpoint {d.commit[:8]}")
        return CheckResult("git", Status.SKIPPED, "nothing to commit")

    @staticmethod
    def _verification(d: EvaluationInput) -> CheckResult:
        """The phase actually changed something and that state was tested."""
        if d.dry_run:
            return CheckResult("verification", Status.SKIPPED, "dry-run")
        if d.phase_changed_files is None or d.tests is None:
            return CheckResult("verification", Status.UNAVAILABLE, "phase diff or test run unknown")
        if d.unresolved_patches:
            return CheckResult("verification", Status.FAIL,
                               f"patch(es) not applied: {', '.join(d.unresolved_patches)}")
        if d.phase_changed_files == 0:
            return CheckResult("verification", Status.FAIL, "the phase produced no changes")
        if d.tests.get("passed") is None:
            return CheckResult("verification", Status.UNAVAILABLE, "changes were not covered by any test run")
        return CheckResult("verification", Status.PASS, f"{d.phase_changed_files} file(s) changed and tested")


def _originals(items: list[dict]) -> str:
    return ", ".join(repr(i.get("original_severity")) for i in items[:5])
