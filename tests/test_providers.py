import asyncio
import json
import subprocess

import pytest

from ai_lab.config import load_settings, parse_target
from ai_lab.errors import ConfigurationError, ProviderError, RateLimitError
from ai_lab.providers import ProviderChain, ProviderFactory, ProviderResponse
from ai_lab.providers.base import AIProvider
from ai_lab.providers.claude_cli import ClaudeCLIProvider
from ai_lab.providers.ollama import OllamaProvider
from ai_lab.providers.openai_compat import OpenAICompatibleProvider


def test_parse_target_keeps_ollama_tag():
    t = parse_target("ollama:qwen2.5-coder:7b")
    assert (t.provider, t.model) == ("ollama", "qwen2.5-coder:7b")
    assert parse_target("claude_cli").model is None


def test_role_config_and_fallbacks(lab_home):
    s = load_settings(lab_home, overrides={"DEVELOPER_PROVIDER": "gemini", "DEVELOPER_MODEL": "m1",
                                           "DEVELOPER_FALLBACK": "groq:m2, ollama:qwen2.5-coder:7b"})
    role = s.role("developer")
    assert str(role.primary) == "gemini:m1"
    assert [str(f) for f in role.fallbacks] == ["groq:m2", "ollama:qwen2.5-coder:7b"]
    with pytest.raises(ConfigurationError):
        s.role("planner")


def test_dotenv_is_read_but_not_exported(lab_home, monkeypatch):
    import os
    (lab_home / ".env").write_text('GROQ_API_KEY="gsk_fromdotenv123"\nMODE=safe # comment\n')
    s = load_settings(lab_home)
    assert s.get("GROQ_API_KEY") == "gsk_fromdotenv123" and s.mode == "safe"
    assert "gsk_fromdotenv123" in s.secret_values()
    assert os.environ.get("GROQ_API_KEY") != "gsk_fromdotenv123"


def test_factory_builds_each_kind(lab_home):
    s = load_settings(lab_home, overrides={"GROQ_API_KEY": "k" * 10, "MYPROXY_BASE_URL": "http://localhost:9999/v1"})
    assert isinstance(ProviderFactory.create("ollama", s), OllamaProvider)
    assert isinstance(ProviderFactory.create("claude_cli", s), ClaudeCLIProvider)
    groq = ProviderFactory.create("groq", s)
    assert isinstance(groq, OpenAICompatibleProvider) and "groq.com" in groq.base_url
    assert ProviderFactory.create("9router", s).base_url == "http://localhost:20128/v1"
    assert ProviderFactory.create("myproxy", s).base_url == "http://localhost:9999/v1"
    with pytest.raises(ConfigurationError):
        ProviderFactory.create("nonexistent", s)
    from ai_lab.providers.gemini_cli import GeminiCLIProvider
    assert isinstance(ProviderFactory.create("gemini_cli", s), GeminiCLIProvider)


class _Stub(AIProvider):
    def __init__(self, name, behaviour):
        self.name, self.behaviour = name, behaviour

    async def generate(self, messages, model=None, system=None, tools=None, json_mode=False):
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        return ProviderResponse(self.behaviour, self.name, model)


class _StubFactory(ProviderFactory):
    stubs: dict = {}

    @classmethod
    def create(cls, provider_name, config):
        return cls.stubs[provider_name]


def _chain(lab_home, stubs, fallback_enabled="true"):
    _StubFactory.stubs = stubs
    s = load_settings(lab_home, overrides={"REVIEWER_PROVIDER": "a", "REVIEWER_MODEL": "m",
                                           "REVIEWER_FALLBACK": "b:m2,c:m3",
                                           "PROVIDER_FALLBACK_ENABLED": fallback_enabled})
    return ProviderChain("reviewer", s, factory=_StubFactory)


def test_chain_falls_back_on_rate_limit(lab_home):
    chain = _chain(lab_home, {"a": _Stub("a", RateLimitError("429")), "b": _Stub("b", ProviderError("down")),
                              "c": _Stub("c", "hello")})
    response = asyncio.run(chain.generate([{"role": "user", "content": "x"}]))
    assert (response.text, response.provider, response.model) == ("hello", "c", "m3")


def test_chain_skips_permanently_broken_provider(lab_home):
    from ai_lab.errors import ProviderAuthError

    class Counting(_Stub):
        calls = 0

        async def generate(self, *a, **k):
            Counting.calls += 1
            raise ProviderAuthError("account not eligible")

    chain = _chain(lab_home, {"a": Counting("a", None), "b": _Stub("b", "from b")})
    for _ in range(3):
        assert asyncio.run(chain.generate([{"role": "user", "content": "x"}])).provider == "b"
    assert Counting.calls == 1 and "a:m" in chain.disabled  # tried once, then skipped


def test_chain_retries_rate_limited_provider_next_call(lab_home):
    chain = _chain(lab_home, {"a": _Stub("a", RateLimitError("429")), "b": _Stub("b", "ok")})
    asyncio.run(chain.generate([{"role": "user", "content": "x"}]))
    assert chain.disabled == {}  # quota errors are transient: try the primary again next time


def test_gemini_cli_ineligible_account_is_auth_error():
    from ai_lab.errors import ProviderAuthError
    from ai_lab.providers.gemini_cli import GeminiCLIProvider
    proc = subprocess.CompletedProcess([], 1, "", "Code Assist for individuals. To continue using Gemini, "
                                                 "please migrate to the Antigravity suite of products")
    with pytest.raises(ProviderAuthError, match="GEMINI_API_KEY"):
        GeminiCLIProvider()._parse(proc, None, 1)


def test_chain_respects_disabled_fallback(lab_home):
    chain = _chain(lab_home, {"a": _Stub("a", RateLimitError("429")), "b": _Stub("b", "never")}, "false")
    with pytest.raises(ProviderError, match="All providers failed"):
        asyncio.run(chain.generate([{"role": "user", "content": "x"}]))


def test_chain_surfaces_primary_misconfiguration(lab_home):
    chain = _chain(lab_home, {"a": _Stub("a", ConfigurationError("no key")), "b": _Stub("b", "x")})
    with pytest.raises(ConfigurationError):
        asyncio.run(chain.generate([{"role": "user", "content": "x"}]))


def test_openai_provider_retries_once_on_5xx(monkeypatch):
    import ai_lab.providers.openai_compat as oc
    calls = []

    def fake(method, url, provider, payload, headers, timeout):
        calls.append(payload)
        if len(calls) == 1:
            raise ProviderError("503 high demand", provider, 503)
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(oc, "request_json", fake)
    p = OpenAICompatibleProvider("gemini", "https://x", "k")
    p.retry_delay = 0
    assert asyncio.run(p.generate([{"role": "user", "content": "x"}], model="m")).text == "ok" and len(calls) == 2

    calls.clear()
    monkeypatch.setattr(oc, "request_json", lambda *a: calls.append(1) or (_ for _ in ()).throw(ProviderError("bad", "g", 404)))
    with pytest.raises(ProviderError):
        asyncio.run(p.generate([{"role": "user", "content": "x"}], model="m"))
    assert len(calls) == 1  # 4xx is not retried


def test_openai_provider_requires_key_for_remote():
    provider = OpenAICompatibleProvider("groq", "https://api.groq.com/openai/v1", None)
    with pytest.raises(ConfigurationError):
        asyncio.run(provider.generate([{"role": "user", "content": "x"}], model="m"))


def _completed(stdout, code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def test_claude_cli_parses_result():
    p = ClaudeCLIProvider()
    r = p._parse(_completed(json.dumps({"type": "result", "is_error": False, "result": "pong", "usage": {"x": 1}})),
                 None, 1.0)
    assert r.text == "pong" and r.model == "default"


def test_claude_cli_maps_usage_limit():
    p = ClaudeCLIProvider()
    with pytest.raises(RateLimitError):
        p._parse(_completed(json.dumps({"is_error": True, "result": "Claude usage limit reached"}), 1), None, 1.0)


def test_claude_cli_strips_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-not-be-used")
    assert "ANTHROPIC_API_KEY" not in ClaudeCLIProvider()._env()
    assert "ANTHROPIC_API_KEY" in ClaudeCLIProvider(use_api_key=True)._env()
