"""Deterministic static security scan (no LLM, no false "creativity").

Conservative, high-signal patterns only: exposed secrets and well-known
dangerous APIs. Every finding points to a real file and line with evidence.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from ..execution.workspace import Workspace
from ..secret_guard import REDACTED, TOKEN_PATTERNS, Redactor

# Evidence is stored in state, logs and VERIFICATION.md: it must never carry the secret itself.
_EVIDENCE_REDACTOR = Redactor()

CATEGORIES = ("secret", "injection", "command-execution", "deserialization", "path-traversal", "xss", "ssrf",
              "crypto", "config", "permissions", "dependency", "other")
MAX_FILE_BYTES = 400_000
TEXT_EXTENSIONS = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".cs", ".php",
                   ".rb", ".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".conf", ".sh", ".ps1", ".sql", ".html",
                   ".vue", ".svelte", ".env.example", ".md")


@dataclass
class Finding:
    severity: str
    category: str
    file: str
    line: int
    rule: str
    description: str
    evidence: str
    suggested_fix: str = ""
    source: str = "static"
    verified: bool = True      # False: AI finding without file/line/evidence -> never blocking by itself
    preexisting: bool = False  # already present before this phase (dependency audit baseline)
    original_severity: str | None = None  # raw model value when severity == "invalid" (not recognized)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Rule:
    id: str
    pattern: re.Pattern
    severity: str
    category: str
    description: str
    fix: str
    extensions: tuple[str, ...] = ()


def _r(p: str, flags: int = 0) -> re.Pattern:
    return re.compile(p, flags)


RULES: tuple[Rule, ...] = (
    # The secret word must END the name (PAYMENT_API_KEY, DATABASE_PASSWORD, GITHUB_TOKEN, "api_key": ...), so
    # TOKEN_ALPHABET, max_tokens or password_hint are not credentials. Placeholders are skipped (_placeholder).
    # Anchored at the start of the identifier (no match attempt after every "_": linear, not quadratic), and an
    # optional type annotation (KEY: str = "...").
    Rule("hardcoded-credential", _r(r"""(?i)(?<![A-Za-z0-9_])_*(?:[A-Za-z0-9]+_)*(?:password|passwd|secret|"""
                                    r"""secret_?key|api_?key|api_?token|access_?key|access_?token|auth_?token|"""
                                    r"""private_?key|token)["']?(?:\s*:\s*[A-Za-z_][\w\[\],. |]*)?\s*[:=]\s*"""
                                    r"""(["'])(?P<value>[^"'\s]{8,})\1"""),
         "high", "secret", "Hardcoded credential", "Read it from an environment variable and document a dummy value in .env.example."),
    Rule("url-credential", _r(r"""\b[A-Za-z][A-Za-z0-9+.\-]*://[^\s/:@"'<>]*:(?P<value>[^\s/@"'<>]+)@"""),
         "high", "secret", "Password embedded in a URL", "Read the URL (or its password) from an environment variable."),
    Rule("py-shell-true", _r(r"\bsubprocess\.\w+\([^)]*shell\s*=\s*True"), "high", "command-execution",
         "subprocess with shell=True", "Pass an argument list without shell=True.", (".py",)),
    Rule("py-os-system", _r(r"\bos\.(system|popen)\s*\("), "high", "command-execution",
         "os.system/os.popen runs a shell command", "Use subprocess.run with an argument list.", (".py",)),
    Rule("py-eval", _r(r"(?<![\w.])(eval|exec)\s*\("), "high", "command-execution",
         "eval/exec executes arbitrary code", "Parse the data explicitly (e.g. ast.literal_eval, json).", (".py",)),
    Rule("py-pickle", _r(r"\b(pickle|cPickle|dill)\.loads?\s*\("), "high", "deserialization",
         "Unpickling data can execute code", "Use JSON or another data-only format for untrusted data.", (".py",)),
    Rule("py-yaml-load", _r(r"\byaml\.load\s*\((?![^)]*SafeLoader)"), "high", "deserialization",
         "yaml.load without SafeLoader", "Use yaml.safe_load.", (".py",)),
    Rule("py-sql-format", _r(r"""\.execute(many)?\(\s*(f["']|["'][^"']*["']\s*(%|\.format\())""", re.I), "high", "injection",
         "SQL built with string formatting", "Use parameterized queries (placeholders + parameters).", (".py",)),
    Rule("tls-verify-off", _r(r"\bverify\s*=\s*False\b"), "medium", "crypto",
         "TLS certificate verification disabled", "Keep verification on; configure a CA bundle if needed.", (".py",)),
    Rule("weak-hash-password", _r(r"(?i)\b(md5|sha1)\s*\([^)]*pass"), "high", "crypto",
         "Password hashed with a fast hash", "Use argon2, bcrypt or scrypt.", (".py", ".js", ".ts")),
    Rule("flask-debug", _r(r"\.run\([^)]*debug\s*=\s*True"), "medium", "config",
         "Debug server enabled", "Disable debug mode outside local development.", (".py",)),
    Rule("js-eval", _r(r"(?<![\w.])(eval|new\s+Function)\s*\("), "high", "command-execution",
         "eval/new Function executes arbitrary code", "Parse data explicitly.", (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")),
    Rule("js-child-exec", _r(r"\b(child_process\.)?exec(Sync)?\s*\(\s*[`'\"][^`'\"]*\$\{"), "high", "command-execution",
         "Shell command built from interpolated input", "Use execFile/spawn with an argument array.", (".js", ".ts", ".mjs", ".cjs")),
    Rule("xss-inner-html", _r(r"\.innerHTML\s*=(?!\s*['\"`]\s*['\"`])|dangerouslySetInnerHTML"), "medium", "xss",
         "Raw HTML injection point", "Render text (textContent) or sanitize with a vetted library.", (".js", ".jsx", ".ts", ".tsx", ".vue", ".html")),
    Rule("chmod-777", _r(r"\bchmod\b[^\n]*\b777\b|0o?777\b"), "medium", "permissions",
         "World-writable permissions", "Use the minimum permissions required.", ()),
    Rule("cors-wildcard-credentials", _r(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\][^\n]*allow_credentials\s*=\s*True", re.S),
         "medium", "config", "CORS allows any origin with credentials", "List the allowed origins explicitly.", (".py",)),
)


def _is_test_file(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return "/tests/" in f"/{rel.lower()}" or name.startswith("test_") or ".test." in name or ".spec." in name


class SecurityScanner:
    def __init__(self, workspace: Workspace):
        self.workspace = workspace

    def scan(self, files: list[str] | None = None) -> list[Finding]:
        findings: list[Finding] = []
        for rel in files if files is not None else self.workspace.list_files():
            if not rel.lower().endswith(TEXT_EXTENSIONS):
                continue
            try:
                if (self.workspace.root / rel).stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            text = self.workspace.read_file(rel)
            if text:
                findings.extend(self._scan_text(rel, text))
        return findings

    def _scan_text(self, rel: str, text: str) -> list[Finding]:
        out: list[Finding] = []
        lowered = rel.lower()
        in_tests = _is_test_file(rel)
        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped:
                continue
            for pattern in TOKEN_PATTERNS:  # real-looking tokens/keys, also inside comments
                if pattern.search(line):
                    out.append(Finding("critical" if not in_tests else "medium", "secret", rel, number,
                                       "exposed-token", "Token or private key committed in source",
                                       _EVIDENCE_REDACTOR(stripped)[:160], "Remove it, rotate the key and load it from the environment."))
                    break
            if stripped.startswith(("#", "//", "*", "<!--")):
                continue  # code patterns in comments are not executable
            for rule in RULES:
                if rule.extensions and not lowered.endswith(rule.extensions):
                    continue
                match = rule.pattern.search(line)
                if match and not _placeholder(match):
                    severity = rule.severity
                    if in_tests or lowered.endswith((".md", ".example")):
                        severity = "low"  # fixtures and docs: report, never block
                    out.append(Finding(severity, rule.category, rel, number, rule.id, rule.description,
                                       _EVIDENCE_REDACTOR(stripped)[:160], rule.fix))
        return out


SECRET_RULES = ("exposed-token", "hardcoded-credential", "url-credential")
PLACEHOLDER = re.compile(r"(?i)^(?:\$\{?|<|\{\{|%\(|\*{3,}|x{4,})|changeme|change[_-]me|example|placeholder|dummy|"
                         r"your[_-]|^(?:password|passw0rd|secret|token)$")


def _placeholder(match: re.Match) -> bool:
    """Obvious non-secrets in a secret-looking assignment: ${VAR}, <your-key>, changeme, [REDACTED], xxxx..."""
    value = match.groupdict().get("value")
    return value is not None and (REDACTED in value or bool(PLACEHOLDER.search(value)) or len(set(value)) == 1)


def blocking(findings: list, severities: tuple[str, ...] = ("critical", "high")) -> list:
    """Findings that must stop a phase: severe, verified and introduced (not preexisting)."""
    def get(f, key, default=None):
        return getattr(f, key, default) if isinstance(f, Finding) else f.get(key, default)
    return [f for f in findings if get(f, "severity") in severities and get(f, "verified", True)
            and not get(f, "preexisting", False)]
