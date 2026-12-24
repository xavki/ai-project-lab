"""Provider layer: timeouts are distinguishable, chain failures keep their causes, optional timeout key."""

import asyncio
import urllib.error

import pytest

from ai_lab.config import load_settings
from ai_lab.errors import ProviderError, ProviderTimeoutError, ProviderUnavailableError
from ai_lab.providers import http as http_module
from ai_lab.providers.factory import ProviderChain, ProviderFactory, _ollama


def test_timeout_seconds_is_optional_and_existing_default_unchanged(lab_home):
    assert _ollama("ollama", load_settings(lab_home)).timeout == 600
    assert _ollama("ollama", load_settings(lab_home, overrides={"OLLAMA_TIMEOUT_SECONDS": "45"})).timeout == 45


def test_http_timeout_is_classified_as_timeout(monkeypatch):
    def slow(*a, **k):
        raise urllib.error.URLError(TimeoutError("timed out"))
    monkeypatch.setattr(http_module.urllib.request, "urlopen", slow)
    with pytest.raises(ProviderTimeoutError):
        http_module.request_json("GET", "http://localhost:11434/api/tags", "ollama", timeout=1)
    monkeypatch.setattr(http_module.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError(ConnectionRefusedError())))
    with pytest.raises(http_module.ProviderUnavailableError) as err:
        http_module.request_json("GET", "http://localhost:11434/api/tags", "ollama", timeout=1)
    assert not isinstance(err.value, ProviderTimeoutError)


def test_a_timeout_is_still_an_unavailable_error_for_existing_handling():
    assert issubclass(ProviderTimeoutError, ProviderUnavailableError)


def test_chain_failure_keeps_the_original_exceptions(lab_home, monkeypatch):
    class Down:
        async def generate(self, *a, **k):
            raise ProviderTimeoutError("slow", "x")
    monkeypatch.setattr(ProviderFactory, "create", classmethod(lambda cls, name, cfg: Down()))
    settings = load_settings(lab_home, overrides={"DEVELOPER_PROVIDER": "x", "DEVELOPER_FALLBACK": "y"})
    with pytest.raises(ProviderError) as err:
        asyncio.run(ProviderChain("developer", settings).generate([{"role": "user", "content": "hi"}]))
    assert [type(e) for e in err.value.attempts] == [ProviderTimeoutError, ProviderTimeoutError]
