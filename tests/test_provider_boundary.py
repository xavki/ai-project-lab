"""H8: no secret written in the workspace reaches a provider, checked where the provider receives it.

ProviderChain.generate is the single boundary for every provider (Claude CLI, Gemini API/CLI, OpenAI-compatible,
Ollama): it redacts the system prompt and every message before the provider is called, on top of the redaction
each path already does (file contents c9408ce, diffs, tool results, capability sections, test output, logs).

These tests capture what the provider itself receives (stub providers behind the real ProviderChain, and the
Ollama HTTP payload), not the output of a redaction function."""

import asyncio
import json

from conftest import ScriptedLLM, needs_git
from test_context import READ
from test_patches import _setup
from test_research import RESEARCH_ON, REWRITE, SUMMARY_ON, FakeOllama

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.config import load_settings
from ai_lab.orchestrator import Orchestrator
from ai_lab.providers import ollama as ollama_module
from ai_lab.providers.base import AIProvider, ProviderResponse
from ai_lab.providers.factory import ProviderChain, ProviderFactory

AWS = "AKIA" + "QX7RZ3M2K9TBV4PD"
DB_PASSWORD = "Hunter2-very-secret"
JSON_KEY = "fake-json-api-key-4242"
PAYMENT = "pay_live_" + "9fK2mQ7xT4vB8nR1cW6zL3hJ"
ENV_SECRET = "env-configured-secret-777"  # a value from the configuration (.env), wherever it appears
SECRETS = (AWS, DB_PASSWORD, JSON_KEY, PAYMENT, ENV_SECRET)
SETTINGS_PY = (f'AWS_ACCESS_KEY_ID = "{AWS}"\nPAYMENT_API_KEY = "{PAYMENT}"\n'
               f'DATABASE_URL = "postgres://app:{DB_PASSWORD}@db.internal/app"\n'
               f'OPTIONS = {{"api_key": "{JSON_KEY}", "retries": 3}}\nLABEL = "{ENV_SECRET}"\n')
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})
# A model reply that echoes a secret: it then travels in the feedback to the next Developer prompt.
REJECT_ECHO = json.dumps({"approved": False, "score": 3, "summary": f"remove the key {AWS} from settings.py",
                          "issues": []})
NO_FINDINGS = json.dumps({"summary": "nothing", "findings": []})


class Capturing(AIProvider):
    """Stands in for a real provider behind the real ProviderChain: records exactly what it receives."""

    def __init__(self, name, replies):
        self.name, self.replies, self.received = name, list(replies), []

    async def generate(self, messages, model=None, system=None, tools=None, json_mode=False):
        self.received.append({"system": system, "messages": messages})
        return ProviderResponse(self.replies.pop(0) if self.replies else APPROVE, self.name, model)


def test_provider_chain_redacts_what_every_provider_receives(lab_home):
    settings = load_settings(lab_home, overrides={"REVIEWER_PROVIDER": "a", "REVIEWER_MODEL": "m",
                                                  "SERVICE_TOKEN": ENV_SECRET})
    provider = Capturing("a", ["ok"])

    class Factory(ProviderFactory):
        @classmethod
        def create(cls, name, config):
            return provider

    chain = ProviderChain("reviewer", settings, factory=Factory)
    asyncio.run(chain.generate([{"role": "user", "content": SETTINGS_PY}], system=f"context {AWS}"))
    received = json.dumps(provider.received)
    assert all(secret not in received for secret in SECRETS) and "[REDACTED]" in received


@needs_git
def test_end_to_end_every_provider_boundary(lab_home, monkeypatch):
    """Developer, Reviewer and Security through the real ProviderChain to capturing providers; Research and
    Summary through Ollama's HTTP payload. The workspace holds the secrets and a reviewer echoes one."""
    dev = Capturing("stubdev", [REWRITE, REWRITE, REWRITE])
    rev = Capturing("stubrev", [REJECT_ECHO, APPROVE, APPROVE])
    sec = Capturing("stubsec", [NO_FINDINGS] * 3)
    builders = dict(ProviderFactory._builders)
    builders.update({"stubdev": lambda n, s: dev, "stubrev": lambda n, s: rev, "stubsec": lambda n, s: sec})
    monkeypatch.setattr(ProviderFactory, "_builders", builders)
    fake = FakeOllama()
    monkeypatch.setattr(ollama_module, "request_json", fake)
    settings = _setup(lab_home, {**RESEARCH_ON, **SUMMARY_ON, "SECURITY_REVIEW": "phase", "SERVICE_TOKEN": ENV_SECRET,
                                 "DEVELOPER_PROVIDER": "stubdev", "REVIEWER_PROVIDER": "stubrev",
                                 "SECURITY_PROVIDER": "stubsec", "MAX_ITERATIONS": "3"})
    (settings.workspace / "settings.py").write_text(SETTINGS_PY, encoding="utf-8")
    asyncio.run(Orchestrator(settings, out=lambda _: None).run("tidy calc", use_planner=False))
    assert len(dev.received) >= 2 and rev.received and sec.received and fake.sent  # every boundary was exercised
    assert "remove the key" in json.dumps(dev.received[1])                        # the echo reached the Developer
    for name, payload in (("developer", dev.received), ("reviewer", rev.received), ("security", sec.received),
                          ("ollama", fake.sent)):
        text = json.dumps(payload)
        leaked = [s for s in SECRETS if s in text]
        assert not leaked, f"{name} received {leaked}"
    assert "settings.py" in json.dumps(dev.received[0]) and "[REDACTED]" in json.dumps(dev.received[0])


@needs_git
def test_hybrid_context_tool_reads_are_redacted(lab_home):
    """Hybrid mode pushes no file contents; the Developer reads them with tools, whose results are redacted."""
    settings = load_settings(lab_home, mode="autonomous", overrides={"CONTEXT_MODE": "hybrid",
                                                                    "SECURITY_REVIEW": "off", "MAX_ITERATIONS": "2"})
    from test_patches import ORIGINAL

    from ai_lab.vcs import GitManager
    git = GitManager(settings.workspace)
    git.ensure_repo()
    (settings.workspace / "calc.py").write_text(ORIGINAL, encoding="utf-8")
    (settings.workspace / "settings.py").write_text(SETTINGS_PY, encoding="utf-8")
    git.checkpoint("initial")
    dev = ScriptedLLM([READ.replace("calc.py", "settings.py"), REWRITE])
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM([APPROVE])),
                        out=lambda _: None)
    asyncio.run(orch.run("tidy calc", use_planner=False))
    first, second = json.dumps(dev.calls[0]), json.dumps(dev.calls[1])
    assert "contents NOT included" in first and "settings.py" in first
    assert "[REDACTED]" in second and "secret value(s) were redacted from this tool result" in second
    assert not [s for s in (AWS, DB_PASSWORD, JSON_KEY, PAYMENT) if s in first + second]
