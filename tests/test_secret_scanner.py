"""H8.2: hardcoded credentials named *_API_KEY / *_API_TOKEN / *_SECRET / *_PASSWORD / *_TOKEN are detected.

Found by the H7 benchmark: `PAYMENT_API_KEY = "..."` was missed (the rule needed a word boundary before
"api_key"). All values are fake."""

import pytest

from ai_lab.execution import Workspace
from ai_lab.security.scanner import SECRET_RULES, SecurityScanner, blocking


def scan(tmp_path, line, name="app/settings.py"):
    path = tmp_path / name  # a fixture on disk, not an agent write (agents may not write [REDACTED])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(line + "\n", encoding="utf-8")
    return SecurityScanner(Workspace(tmp_path)).scan()


@pytest.mark.parametrize("line", [
    'PAYMENT_API_KEY = "pay_live_3NlsMnrx8MgavQ8q"',
    'STRIPE_API_KEY = "rk_fake_9fK2mQ7xT4vB8nR1"',
    'DATABASE_PASSWORD = "Vx8-pR2qLm9z"',
    'GITHUB_API_TOKEN = "fake0123456789abcdef"',
    'WEBHOOK_SECRET = "whsec_fake_0123456789"',
    'SECRET_KEY = "django-insecure-abc123xyz"',
    'AWS_SECRET_ACCESS_KEY = "fake/abcdEFGH1234ijklMNOP"',
    'settings = {"api_key": "abcd1234efgh"}',
    "password: 'Vx8-pR2qLm9z'",
])
def test_secret_assignments_are_detected_and_block(tmp_path, line):
    findings = scan(tmp_path, line)
    assert [f.rule for f in findings] == ["hardcoded-credential"]
    assert blocking(findings) and findings[0].category == "secret"
    assert line.split("=")[-1].split(":")[-1].strip(" '\"}") not in findings[0].evidence  # evidence is redacted


@pytest.mark.parametrize("line", [
    'TOKEN_ALPHABET = "abcdefghijklmnop"',         # the secret word does not end the name
    'max_tokens = "100000000"',
    'password_hint = "first-pet-name"',
    'API_KEY = ""',                                # empty
    'API_KEY = "short"',                           # too short to be a key
    'API_KEY = "${PAYMENT_KEY}"',                  # placeholders
    'API_KEY = "<your-api-key>"',
    'DB_PASSWORD = "changeme123"',
    'password = "xxxxxxxxxx"',
    'API_KEY = "[REDACTED]"',                      # already redacted
    'api_key = os.environ["PAYMENT_API_KEY"]',     # not a literal
    '# PAYMENT_API_KEY = "pay_live_3NlsMnrx8MgavQ8q"',  # comments are documentation for the rules
])
def test_obvious_non_secrets_are_not_findings(tmp_path, line):
    assert scan(tmp_path, line) == []


def test_url_with_a_password(tmp_path):
    findings = scan(tmp_path, 'DATABASE_URL = "postgres://app:Hunter2-very-secret@db.internal/app"')
    assert [f.rule for f in findings] == ["url-credential"] and "url-credential" in SECRET_RULES
    assert "Hunter2-very-secret" not in findings[0].evidence and blocking(findings)


@pytest.mark.parametrize("line", [
    'DATABASE_URL = "postgres://app:${DB_PASSWORD}@db.internal/app"',
    'URL = "https://user@example.com/path"',
    'HEALTH = "http://localhost:8080/health"',
    'URL = "postgres://app:[REDACTED]@db/app"',
])
def test_urls_without_a_real_password(tmp_path, line):
    assert scan(tmp_path, line) == []


def test_fixtures_and_docs_are_reported_but_never_block(tmp_path):
    findings = scan(tmp_path, 'PAYMENT_API_KEY = "pay_live_3NlsMnrx8MgavQ8q"', name="tests/test_payments.py")
    assert [f.severity for f in findings] == ["low"] and not blocking(findings)


def test_json_style_secrets_are_redacted_in_evidence_and_logs():
    from ai_lab.secret_guard import Redactor
    assert Redactor()('{"api_key": "abcd1234efgh", "name": "demo"}') == '{"api_key": "[REDACTED]", "name": "demo"}'


# ------------------------------------- H8 review: references are not literals
@pytest.mark.parametrize(("line", "name"), [
    ('PAYMENT_API_KEY = os.environ["PAYMENT_API_KEY"]', "app/settings.py"),
    ('PAYMENT_API_KEY = os.getenv("PAYMENT_API_KEY")', "app/settings.py"),
    ('PAYMENT_API_KEY = os.getenv("PAYMENT_API_KEY", "")', "app/settings.py"),
    ('client = Client(api_key=os.environ["PAYMENT_API_KEY"])', "app/settings.py"),
    ("const PAYMENT_API_KEY = process.env.PAYMENT_API_KEY;", "src/config.js"),
    ("const key = process.env.PAYMENT_API_KEY", "src/config.js"),
    ("API_KEY = SECRET_VALUE", "app/settings.py"),
    ("TOKEN = EXISTING_TOKEN", "app/settings.py"),
    ("PASSWORD = config.password", "app/settings.py"),
])
def test_environment_lookups_and_references_are_not_hardcoded_credentials(tmp_path, line, name):
    assert [f.rule for f in scan(tmp_path, line, name)] == []


@pytest.mark.parametrize("line", [
    'SERVICE_TOKEN = "fake0123456789abcdef"',          # *_TOKEN
    'GITHUB_API_TOKEN = "fake0123456789abcdef"',       # *_API_TOKEN
    'WEBHOOK_SECRET = "whsec_fake_0123456789"',        # *_SECRET
    'DATABASE_PASSWORD = "Vx8-pR2qLm9z"',              # *_PASSWORD
    'PAYMENT_API_KEY = "pay_live_3NlsMnrx8MgavQ8q"',   # *_API_KEY
])
def test_real_literals_by_suffix_are_still_detected(tmp_path, line):
    assert [f.rule for f in scan(tmp_path, line)] == ["hardcoded-credential"]



# --------------------------------------- independent review (Codex) follow-ups
@pytest.mark.parametrize("line", [
    'SERVICE_API_KEY: str = "real-value-987"',
    'DB_PASSWORD: Final[str] = "real-value-987"',
    '_PRIVATE_TOKEN = "fake0123456789ab"',
])
def test_annotated_and_private_assignments_are_detected_and_redacted(tmp_path, line):
    from ai_lab.secret_guard import Redactor
    assert [f.rule for f in scan(tmp_path, line)] == ["hardcoded-credential"]
    value = line.split('"')[1]
    assert value not in Redactor()(line) and "[REDACTED]" in Redactor()(line)


def test_the_credential_rule_is_linear_on_long_lines():
    """A long line of underscored identifiers used to take quadratic time (4 s for 16,000 chars)."""
    import time

    from ai_lab.security.scanner import RULES
    rule = next(r for r in RULES if r.id == "hardcoded-credential").pattern
    start = time.perf_counter()
    rule.search("A_" * 20000 + "NOTACREDENTIAL = 1")
    assert time.perf_counter() - start < 0.5
