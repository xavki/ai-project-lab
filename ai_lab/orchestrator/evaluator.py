"""Final decision for an iteration. `approved` is primary; score is informational."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..agents.reviewer import ReviewResult
from ..security.severity import INVALID
from ..validation.tests import TestReport


@dataclass
class Verdict:
    approved: bool
    reasons: list[str] = field(default_factory=list)


def evaluate(review: ReviewResult, tests: TestReport, *, require_green_tests: bool = True,
             require_tests: bool = True, security_blocking: list | None = None,
             checks_blocking: bool = False, unresolved_patches: list[str] | None = None,
             security_invalid: list | None = None, security_unavailable: list[str] | None = None,
             allow_unverified: tuple[str, ...] = ()) -> Verdict:
    """`security_invalid`: findings whose severity was not recognized. They (and review issues with an
    unrecognized severity) block unless their check is listed in EVAL_ALLOW_UNVERIFIED (`allow_unverified`)."""
    reasons: list[str] = []
    if not review.approved:
        reasons.append("reviewer did not approve")
    blocking = [i for i in review.issues if i.severity == "critical"
                or (i.severity == "high" and i.category == "security")]
    if blocking:
        reasons.append(f"{len(blocking)} critical/high-security issue(s) open even though the reviewer approved"
                       if review.approved else f"{len(blocking)} critical/high-security issue(s)")
    invalid_issues = [i for i in review.issues if i.severity == INVALID]
    if review.approved and invalid_issues and "review" not in allow_unverified:
        reasons.append(f"{len(invalid_issues)} review issue(s) with an unrecognized severity (not verified): "
                       + ", ".join(repr(i.original_severity) for i in invalid_issues[:5]))
    for criterion in review.unmet_criteria:
        reasons.append(f"acceptance criterion not met: {criterion}")
    for finding in security_blocking or []:
        reasons.append(f"security [{finding.severity}] {finding.file}:{finding.line} {finding.description}")
    if security_invalid and "security" not in allow_unverified:
        reasons.append(f"security: {len(security_invalid)} finding(s) with an unrecognized severity (not verified): "
                       + ", ".join(repr(getattr(f, "original_severity", None)) for f in security_invalid[:5]))
    if security_unavailable:  # a required source could not run: incomplete, never approved (not overridable)
        reasons.append(f"security unavailable: {', '.join(security_unavailable)} could not run")
    if checks_blocking:
        reasons += [f"check failed: {c['name']}" for c in (tests.checks or []) if c.get("passed") is False]
    if unresolved_patches:  # the intended change was never applied: the diff under review is not the work
        reasons.append(f"unresolved patch(es): {', '.join(unresolved_patches)}")
    if require_green_tests and tests.passed is False:
        reasons.append("tests are failing")
    if require_tests and tests.passed is None:
        reasons.append("no automated tests were found")
    return Verdict(not reasons, reasons)
