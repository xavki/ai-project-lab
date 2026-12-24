"""Secret handling: protected file patterns and redaction for logs/prompts."""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from pathlib import PurePath

PROTECTED_PATTERNS = (
    ".env", ".env.*", "*.env",
    "credentials.*", "credentials", "secrets.*", "secrets",
    "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "*.jks",
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*",
    ".npmrc", ".pypirc", ".netrc", ".git-credentials",
)
# Template files with dummy values are explicitly allowed.
TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist")

TOKEN_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    # (?<![A-Za-z0-9]) instead of \b: a token after "_" (e.g. in a file name) must still be caught.
    re.compile(r"(?<![A-Za-z0-9])sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?<![A-Za-z0-9])gsk_[A-Za-z0-9]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"(?<![A-Za-z0-9])(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}"),
    re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(authorization:\s*bearer\s+)[A-Za-z0-9._\-]{12,}"),
]

REDACTED = "[REDACTED]"


def is_protected_path(path: str | PurePath) -> bool:
    name = PurePath(path).name.lower()
    if name.endswith(TEMPLATE_SUFFIXES):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in PROTECTED_PATTERNS)


_SECRET_NAME = r"[A-Za-z0-9_]*(?:api[_-]?key|secret|token|passw(?:or)?d|private[_-]?key|access[_-]?key)[A-Za-z0-9_]*"
_SECRET_KEY = re.compile(rf"(?i)^{_SECRET_NAME}$")  # a structured key (dict/JSON) named like a secret
# Only literal values are redacted (quoted strings, or NAME=value lines as in .env files / diffs),
# never expressions such as `password = get_password()`, so code handed to agents stays valid.
ASSIGNMENT_PATTERNS = [
    # also "api_key": "..." and annotated KEY: str = "..."
    re.compile(rf"(?i)\b({_SECRET_NAME}[\"']?(?:\s*:\s*[A-Za-z_][\w\[\],. |]*)?\s*[:=]\s*)([\"'])([^\"'\s]{{6,}})\2"),
    re.compile(rf"(?im)^([+\- ]?\s*(?:export\s+)?{_SECRET_NAME}=)([^\s\"'#]{{6,}})\s*$"),
]


# Credentials embedded in URLs: the password of the userinfo (scheme://user:password@host) and the value of
# query parameters with a secret-looking name (?token=..., &api_key=..., &X-Amz-Signature=...).
# A user name alone (scheme://user@host) is not a secret and is kept, so the URL stays readable.
_SECRET_PARAM = (r"(?:[A-Za-z0-9]+[_\-])*(?:api[_\-]?key|secret|token|passw(?:or)?d|pwd|private[_\-]?key|"
                 r"access[_\-]?key|signature|sig|credential|auth)(?:[_\-][A-Za-z0-9]+)*")  # whole name segments only
URL_PATTERNS = [
    re.compile(r"\b([A-Za-z][A-Za-z0-9+.\-]*://[^\s/:@\"'<>]*:)([^\s/@\"'<>]+)(@)"),
    re.compile(rf"(?i)([?&]{_SECRET_PARAM}=)([^&#\s\"'<>]+)"),
]


class Redactor:
    def __init__(self, secret_values: Iterable[str] = ()):
        # Longest first so a secret containing another is fully masked.
        self._values = sorted({v for v in secret_values if v and len(v) >= 6}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        return self.apply(text)[0]

    def value(self, obj):
        """Redact every string inside a JSON-like structure BEFORE it is serialized: once json.dumps escapes the
        quotes (KEY = \\"value\\"), the assignment patterns no longer see them."""
        if isinstance(obj, str):
            return self(obj)
        if isinstance(obj, dict):  # {"api_key": "..."}: the key carries the context the string alone lacks
            return {k: REDACTED if isinstance(v, str) and len(v) >= 6 and _SECRET_KEY.match(str(k))
                    and REDACTED not in v else self.value(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.value(v) for v in obj]
        return obj

    def apply(self, text: str) -> tuple[str, int]:
        """(redacted text, number of secret values redacted)."""
        if not text:
            return text, 0
        count = 0
        for value in self._values:
            count += text.count(value)
            text = text.replace(value, REDACTED)
        for pattern in TOKEN_PATTERNS:
            if pattern.groups:
                text, n = pattern.subn(lambda m: m.group(1) + REDACTED, text)
            else:
                text, n = pattern.subn(REDACTED, text)
            count += n
        replaced = 0

        def not_secret(value: str) -> bool:
            return REDACTED in value or value.isdigit() or value.lower() in ("true", "false", "none", "null")

        def url_secret(m: re.Match) -> str:
            nonlocal replaced
            if REDACTED in m.group(2):
                return m.group(0)
            replaced += 1
            return m.group(1) + REDACTED + (m.group(3) if m.re.groups > 2 else "")

        for pattern in URL_PATTERNS:
            text = pattern.sub(url_secret, text)

        def quoted_value(m: re.Match) -> str:
            nonlocal replaced
            if not_secret(m.group(3)):  # already masked, or a plain number/boolean
                return m.group(0)
            replaced += 1
            return m.group(1) + m.group(2) + REDACTED + m.group(2)

        def env_value(m: re.Match) -> str:
            nonlocal replaced
            if not_secret(m.group(2)):
                return m.group(0)
            replaced += 1
            return m.group(1) + REDACTED

        quoted, env_line = ASSIGNMENT_PATTERNS
        text = quoted.sub(quoted_value, text)
        text = env_line.sub(env_value, text)
        return text, count + replaced


def redaction_note(count: int, what: str = "content") -> str:
    """Tell the model that data was withheld (so it does not 'fix' a placeholder blindly)."""
    return (f"[AI Project Lab: {count} secret value(s) were redacted from this {what} and replaced with "
            f"{REDACTED}. The real values are not available to you; never ask for or reconstruct them.]\n")
