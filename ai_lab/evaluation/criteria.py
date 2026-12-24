"""Matching the Reviewer's criteria to the phase's acceptance criteria (review contract: docs/REVIEW_CONTRACT.md).

Version 2 (`review_schema_version: 2`): every assessed criterion carries the stable id it was given in
the phase brief (`- [phase-04-c03] text`); matching is by id, so a reviewer that translates or rewords
the text still matches.

Legacy (no `review_schema_version`, or an unknown version - recorded in `notes`): an explicit
compatibility adapter matches by normalized text (case, accents, whitespace, quotes/backticks and
final punctuation are ignored; nothing fuzzier). In version 2, a criterion whose id is not recognized
falls back to the same text matching, and the fallback is recorded.

A phase criterion that cannot be matched reliably is UNAVAILABLE - never PASS.
"""

from __future__ import annotations

import re
import unicodedata

REVIEW_SCHEMA_VERSION = 2


def normalize_text(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii").lower()
    folded = re.sub(r"[`\"'“”‘’]", "", folded)
    return re.sub(r"\s+", " ", folded).strip().rstrip(".;:").strip()


def _expected(criteria: list) -> list[tuple[str, str]]:
    """[(id, text)] from phase criteria given as (id, text) tuples, {"id", "text"} dicts or plain strings."""
    out = []
    for c in criteria:
        if isinstance(c, dict):
            out.append((str(c.get("id") or ""), str(c.get("text") or c.get("criterion") or "")))
        elif isinstance(c, tuple | list):
            out.append((str(c[0] or ""), str(c[1])))
        else:
            out.append(("", str(c)))
    return out


def match_criteria(criteria: list, review: dict) -> tuple[list[dict], list[str]]:
    """For each phase criterion: {"id", "criterion", "matched_by": "id"|"text"|None, "assessment": dict|None}.
    Also returns notes: unknown schema version, id fallbacks, ids the phase does not have."""
    version = review.get("schema_version")
    notes: list[str] = []
    by_id_enabled = version == REVIEW_SCHEMA_VERSION
    if version is not None and not by_id_enabled:
        notes.append(f"unknown review_schema_version {version!r}: treated as legacy (text matching)")
    reviewed = [c for c in review.get("criteria") or [] if isinstance(c, dict)]
    expected = _expected(criteria)
    known_ids = {cid for cid, _ in expected if cid}

    by_id: dict[str, dict] = {}
    if by_id_enabled:
        for c in reviewed:
            cid = str(c.get("id") or "")
            if cid in known_ids and cid not in by_id:
                by_id[cid] = c
            elif cid and cid not in known_ids:
                notes.append(f"reviewer returned an id the phase does not have: {cid!r}")
    by_text: dict[str, dict | None] = {}
    for c in reviewed:
        key = normalize_text(c.get("criterion") or "")
        if key:  # two reviewer entries with the same normalized text are ambiguous: neither is used
            by_text[key] = None if key in by_text else c

    used: set[int] = set()
    items = []
    for cid, text in expected:
        assessment, how = by_id.get(cid) if by_id_enabled and cid else None, "id"
        if assessment is None:
            how = "text"
            candidate = by_text.get(normalize_text(text))
            if candidate is not None and id(candidate) not in used and not (
                    by_id_enabled and str(candidate.get("id") or "") in by_id):
                assessment = candidate
            if by_id_enabled and cid:
                notes.append(f"{cid}: not matched by id" + ("; matched by normalized text" if assessment else
                                                            "; no reliable text match either"))
        if assessment is not None:
            used.add(id(assessment))
        items.append({"id": cid, "criterion": text, "matched_by": how if assessment is not None else None,
                      "assessment": assessment})
    return items, notes


def unmatched_reviewer_criteria(items: list[dict], review: dict) -> list[dict]:
    """Reviewer entries that matched no phase criterion (shown as informative extras)."""
    used = {id(i["assessment"]) for i in items if i["assessment"] is not None}
    return [c for c in review.get("criteria") or [] if isinstance(c, dict) and id(c) not in used]
