"""The single place where a severity written by a model becomes a severity the system acts on.

Spanish and English, with or without accents, any case:

    crítica / crítico / critical -> critical      alta / alto / high  -> high
    media / medio / medium       -> medium        baja / bajo / low   -> low

Anything else (including a missing value) is INVALID: the finding is kept, its
original value is recorded as received, and it is never downgraded to a lower
severity. A security check with an INVALID finding can never resolve to PASS.
"""

from __future__ import annotations

import unicodedata

SEVERITIES = ("critical", "high", "medium", "low")
INVALID = "invalid"
MISSING = "(missing)"  # recorded as the original value when the model sent no severity at all

_ALIASES = {
    "critical": "critical", "critica": "critical", "critico": "critical",
    "high": "high", "alta": "high", "alto": "high",
    "medium": "medium", "media": "medium", "medio": "medium",
    "low": "low", "baja": "low", "bajo": "low",
}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").strip().lower()


def normalize_severity(value: object) -> tuple[str, str | None]:
    """(severity, original). `original` is None when the value was recognized, else the raw value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return INVALID, MISSING
    raw = str(value)
    known = _ALIASES.get(_fold(raw))
    return (known, None) if known else (INVALID, raw)


def invalid_findings(findings: list) -> list:
    """Findings (objects or dicts) whose severity could not be recognized."""
    return [f for f in findings
            if (getattr(f, "severity", None) if not isinstance(f, dict) else f.get("severity")) == INVALID]
