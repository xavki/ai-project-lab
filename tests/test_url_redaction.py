"""H8.1: credentials embedded in URLs are redacted by the existing Redactor everywhere it is used.

Found by the H7 benchmark: `DATABASE_URL = "postgresql://user:password@host/db"` was not redacted because the
variable name does not look like a secret. All values below are fake."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git
from test_iteration_summary import FAILING, narrative
from test_patches import APPROVE, _setup
from test_research import RESEARCH_ON, REWRITE, SUMMARY_ON, FakeOllama
from test_tools import registry

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.execution import Workspace
from ai_lab.observability import EventLog
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.context import ContextBuilder
from ai_lab.providers import ollama as ollama_module
from ai_lab.secret_guard import REDACTED, Redactor

PASSWORD = "Hunter2-very-secret"
QUERY_KEY = "QQQ-fake-query-key-777"
URL = f"postgres://app:{PASSWORD}@db.internal:5432/app?sslmode=require&api_key={QUERY_KEY}"


@pytest.mark.parametrize(("text", "expected"), [
    ("https://user:password123@example.com/path", f"https://user:{REDACTED}@example.com/path"),
    ("postgres://user:password@host/db", f"postgres://user:{REDACTED}@host/db"),
    ("redis://:only-a-password@cache:6379/0", f"redis://:{REDACTED}@cache:6379/0"),
    ("https://x-access-token:tok_abcdef123456@github.com/o/r.git",
     f"https://x-access-token:{REDACTED}@github.com/o/r.git"),                    # token as the password
    ("https://api.example.com/v1?access_token=abc123def&page=2",
     f"https://api.example.com/v1?access_token={REDACTED}&page=2"),               # token in the query string
    ("https://s3.example.com/f?X-Amz-Signature=deadbeef12&x=1", f"https://s3.example.com/f?X-Amz-Signature={REDACTED}&x=1"),
    (URL, f"postgres://app:{REDACTED}@db.internal:5432/app?sslmode=require&api_key={REDACTED}"),  # several secrets
])
def test_url_credentials_are_redacted(text, expected):
    redacted, count = Redactor().apply(text)
    assert redacted == expected and count >= 1


@pytest.mark.parametrize("text", [
    "https://example.com/path?page=2&sort=asc",       # no credentials
    "https://user@example.com/path",                  # user name without password
    "ssh://git@github.com/owner/repo.git",
    "http://localhost:8080/health",                   # host:port is not user:password
    "https://h.example/x?design=a&author=bob&pagetoken=1",  # names that only contain a secret word
    f"https://user:{REDACTED}@example.com",           # already redacted
])
def test_urls_without_credentials_are_unchanged(text):
    assert Redactor().apply(text) == (text, 0)


def test_assignment_of_a_url_with_a_password(tmp_path):
    line = f'DATABASE_URL = "{URL}"'
    assert PASSWORD not in Redactor()(line) and QUERY_KEY not in Redactor()(line)


# ------------------------------------------------------- every consumer
def test_logs(tmp_path):
    log = EventLog(tmp_path, "run_1", Redactor())
    log.event("agents", "provider_failed", error=f"cannot connect to {URL}")
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.log"))
    assert PASSWORD not in text and QUERY_KEY not in text and REDACTED in text


def test_developer_prompt_file_contents(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("config.py", f'DATABASE_URL = "{URL}"\n')
    prompt = ContextBuilder(ws, redactor=Redactor()).build("goal")
    assert PASSWORD not in prompt and QUERY_KEY not in prompt and "config.py" in prompt


def test_tool_outputs(tmp_path):
    reg, ws = registry(tmp_path)
    ws.write_file("config.py", f'DATABASE_URL = "{URL}"\n')
    content = asyncio.run(reg.execute("read_file", {"path": "config.py"})).content
    assert PASSWORD not in content and QUERY_KEY not in content and "secret value(s) were redacted" in content


@needs_git
def test_end_to_end_never_reaches_models_logs_state_or_summary(lab_home, monkeypatch):
    """Gemini (Developer) and Claude (Reviewer) are scripted, Ollama (Research + Summary) is faked: every
    prompt they receive, the logs, the saved state and ITERATION_SUMMARY.md are checked."""
    fake = FakeOllama(summary=narrative(summary="tests fail"))
    monkeypatch.setattr(ollama_module, "request_json", fake)
    settings = _setup(lab_home, {**RESEARCH_ON, **SUMMARY_ON})
    leaky = FAILING.replace("# filler\n", f"DATABASE_URL = '{URL}'\nprint(DATABASE_URL)\n", 1)
    dev, reviewer = ScriptedLLM([leaky, REWRITE]), ScriptedLLM([APPROVE])
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(reviewer), out=lambda _: None)
    state = asyncio.run(orch.run("tidy calc", use_planner=False))
    assert len(state.iterations) == 2 and state.iterations[0]["tests"]["passed"] is False and reviewer.calls
    sent = json.dumps(dev.calls) + json.dumps(reviewer.calls) + json.dumps(fake.sent)  # every model's prompts
    files = [*settings.logs_dir.rglob("*"), *settings.state_dir.rglob("*"),
             *(settings.workspace / ".project").rglob("*")]
    stored = "".join(p.read_text(encoding="utf-8", errors="replace") for p in files if p.is_file())
    assert "ITERATION_SUMMARY.md" in {p.name for p in files} and "research_result" in stored
    for secret in (PASSWORD, QUERY_KEY):
        assert secret not in sent and secret not in stored
