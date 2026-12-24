"""Deterministic verification of citations made by an auxiliary model.

A citation is {"file", "start_line", "end_line", "quote", "claim"}. It is VERIFIED only if:
1. the file resolves inside the workspace (Workspace.resolve - the existing path guard) and exists;
2. it is readable text (Workspace.read_file: protected files such as .env are never read);
3. start_line..end_line exists (1-based, inclusive);
4. the quote appears in exactly those lines (whitespace-normalized, like the Security agent's evidence).

Anything else is UNVERIFIED and is never handed to the Developer as evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..agents.security import _norm
from ..errors import SandboxError
from ..execution.workspace import Workspace

MIN_QUOTE_CHARS = 4


@dataclass
class Verification:
    item: dict       # normalized citation
    verified: bool
    reason: str = ""


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def normalize_path(value: object) -> str:
    return str(value or "").strip().strip("`\"'").replace("\\", "/").removeprefix("./")


def existing_file(workspace: Workspace, path: str) -> bool:
    try:
        return workspace.read_file(path) is not None
    except SandboxError:
        return False


def verify_citation(workspace: Workspace, raw: object) -> Verification:
    if not isinstance(raw, dict):
        return Verification({"raw": str(raw)[:200]}, False, "citation is not an object")
    file = normalize_path(raw.get("file"))
    start = _int(raw.get("start_line"))
    end = _int(raw.get("end_line")) if raw.get("end_line") is not None else start
    quote = str(raw.get("quote") or "")
    item = {"file": file, "start_line": start, "end_line": end, "quote": quote[:500],
            "claim": str(raw.get("claim") or "")[:300]}
    if not file:
        return Verification(item, False, "no file")
    try:
        text = workspace.read_file(file)
    except SandboxError:
        return Verification(item, False, "file is outside the workspace")
    if text is None:
        return Verification(item, False, "file does not exist or is not readable (binary/protected)")
    lines = text.splitlines()
    if start is None or end is None or not 1 <= start <= end <= len(lines):
        return Verification(item, False, f"line range {raw.get('start_line')}-{raw.get('end_line')} does not exist "
                                         f"({len(lines)} lines)")
    if len(_norm(quote)) < MIN_QUOTE_CHARS:
        return Verification(item, False, "quote missing or too short")
    if _norm(quote) not in _norm("\n".join(lines[start - 1:end])):
        return Verification(item, False, f"quote does not appear in lines {start}-{end}")
    return Verification(item, True)


def verify_all(workspace: Workspace, citations: list) -> tuple[list[dict], list[Verification]]:
    """(verified citations, rejected verifications with their reasons)."""
    results = [verify_citation(workspace, c) for c in citations]
    return [r.item for r in results if r.verified], [r for r in results if not r.verified]


# ------------------------------------------------- security evidence (H3)
VERIFIED, CANDIDATE, REJECTED = "verified", "candidate", "rejected"
MAX_EVIDENCE_LINES = 30
CANDIDATE_SIMILARITY = 0.75  # only decides whether a near-miss reaches the Reviewer; never creates a finding


@dataclass
class Evidence:
    """Code evidence anchored to the workspace file (the source of truth), never to the model's quote.

    actual_code is the REDACTED code at the cited lines: the real code with secrets replaced exactly as in
    what the model saw. The raw code is only used inside check_evidence to compare and is never returned.
    """
    status: str                       # verified | candidate | rejected
    file: str
    start_line: int | None
    end_line: int | None
    model_claim: str                  # what the model quoted (kept apart, never used as the code)
    actual_code: str = ""             # redacted code read from the file at start..end
    reason: str = ""
    file_exists: bool = False
    line_exists: bool = False
    quote_matches: bool = False       # whitespace-insensitive match with the real or the redacted code
    matched_on: str = ""              # "raw" | "redacted" when quote_matches
    similarity: float = 0.0

    def to_dict(self) -> dict:
        return {"status": self.status, "file": self.file, "line": self.start_line, "end_line": self.end_line,
                "model_claim": self.model_claim, "actual_code": self.actual_code, "reason": self.reason,
                "verification": {"file_exists": self.file_exists, "line_exists": self.line_exists,
                                 "quote_matches": self.quote_matches, "matched_on": self.matched_on or None,
                                 "similarity": round(self.similarity, 2)}}


def check_evidence(workspace: Workspace, raw: dict, redactor) -> Evidence:
    """VERIFIED: the quote is the code at those lines (real or redacted form, whitespace-insensitive).
    CANDIDATE: valid file and lines, the quote is a near-miss of that code (model copied it imperfectly).
    REJECTED: anything else (missing/outside/protected file, missing lines, invented or unrelated fragment)."""
    import difflib

    file = normalize_path(raw.get("file"))
    start = _int(raw.get("start_line"))
    end = _int(raw.get("end_line")) if raw.get("end_line") is not None else start
    claim = redactor(str(raw.get("quote") or ""))[:500]
    ev = Evidence(REJECTED, file, start, end, claim)
    if not file:
        ev.reason = "no file"
        return ev
    try:
        text = workspace.read_file(file)
    except SandboxError:
        ev.reason = "file is outside the workspace"
        return ev
    if text is None:
        ev.reason = "file does not exist or is not readable (binary/protected)"
        return ev
    ev.file_exists = True
    lines = text.splitlines()
    if start is None or end is None or not 1 <= start <= end <= len(lines) or end - start >= MAX_EVIDENCE_LINES:
        ev.reason = f"line range {raw.get('start_line')}-{raw.get('end_line')} does not exist ({len(lines)} lines)"
        return ev
    ev.line_exists = True
    raw_code = "\n".join(lines[start - 1:end])
    ev.actual_code = redactor(raw_code)
    quote = _norm(str(raw.get("quote") or ""))
    if len(quote) < MIN_QUOTE_CHARS:
        ev.reason = "quote missing or too short"
        return ev
    if quote in _norm(raw_code):
        ev.status, ev.quote_matches, ev.matched_on = VERIFIED, True, "raw"
        return ev
    if quote in _norm(ev.actual_code):  # the model saw the redacted file: compare like with like
        ev.status, ev.quote_matches, ev.matched_on = VERIFIED, True, "redacted"
        return ev
    ev.similarity = max(difflib.SequenceMatcher(None, quote, _norm(code)).ratio()
                        for code in (raw_code, ev.actual_code))
    if ev.similarity >= CANDIDATE_SIMILARITY:
        ev.status, ev.reason = CANDIDATE, f"quote differs from the code at lines {start}-{end} (near-miss)"
    else:
        ev.reason = f"quote does not match the code at lines {start}-{end}"
    return ev
