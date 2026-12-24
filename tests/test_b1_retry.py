"""B1 amendment A1: retries on HTTP 503/429 only, same model, no fallback, every attempt and wait recorded,
identical in both arms; the stability gate before the campaign."""

import asyncio
import importlib.util
import time

import pytest
from conftest import REPO_ROOT

from ai_lab.errors import ProviderError, ProviderTimeoutError, RateLimitError
from ai_lab.providers.base import AIProvider, ProviderResponse

spec = importlib.util.spec_from_file_location("b1_benchmark", REPO_ROOT / "scripts" / "b1_benchmark.py")
b1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b1)

E503 = ProviderError("gemini: HTTP 503: high demand", "gemini", 503)
E429 = RateLimitError("gemini: HTTP 429: quota", "gemini", 429)


def scripted(*outcomes):
    """A provider call that raises or answers in order; records the model of each attempt."""
    seen = []
    items = list(outcomes)

    async def call():
        seen.append("same-call")
        item = items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return ProviderResponse(item, "gemini", "gemini-3.8-flash", 0.0, {"prompt_tokens": 3})

    return call, seen


def run(call, attempts, waits=(30, 60, 120, 180, 240)):
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    async def go():
        return await b1.call_with_retries(call, attempts, role="developer", provider="gemini",
                                          model="gemini-3.8-flash", waits=waits, sleep=sleep)
    return asyncio.run(go()), slept


def test_the_frozen_policy():
    assert b1.RETRY_WAITS_S == (30, 60, 120, 180, 240) and b1.DEVELOPER_MODEL == "gemini-3.8-flash"
    assert b1.FROZEN["DEVELOPER_FALLBACK"] == "" and b1.FROZEN["PROVIDER_FALLBACK_ENABLED"] == "false"


@pytest.mark.parametrize("error", [E503, E429, RateLimitError("claude_cli: usage limit", "claude_cli")])
def test_transient_errors_are_retried_on_the_same_model(error):
    attempts = []
    call, seen = scripted(error, "answer")
    response, slept = run(call, attempts)
    assert response.text == "answer" and slept == [30] and len(seen) == 2
    assert [(a["retry"], a["ok"], a["waited_before_s"]) for a in attempts] == [(0, False, 0.0), (1, True, 30.0)]
    assert {a["model_requested"] for a in attempts} == {"gemini-3.8-flash"} and attempts[-1]["final"] is True
    assert attempts[0]["transient"] is True
    assert any(marker in attempts[0]["error"] for marker in ("503", "429", "usage limit"))


@pytest.mark.parametrize("error", [ProviderError("gemini: HTTP 500", "gemini", 500),
                                   ProviderError("gemini: HTTP 400 bad request", "gemini", 400),
                                   ProviderTimeoutError("gemini: timed out", "gemini"), ValueError("bug")])
def test_other_errors_are_not_retried(error):
    attempts = []
    call, seen = scripted(error, "never")
    with pytest.raises(type(error)):
        run(call, attempts)
    assert len(seen) == 1 and attempts[0]["final"] is True and attempts[0]["transient"] is False


def test_exhausted_retries_raise_with_every_attempt_and_wait_recorded():
    attempts = []
    call, seen = scripted(*[E503] * 6, "never")
    with pytest.raises(ProviderError):
        run(call, attempts)
    assert len(seen) == 6
    assert [a["waited_before_s"] for a in attempts] == [0.0, 30.0, 60.0, 120.0, 180.0, 240.0]
    assert [a["final"] for a in attempts] == [False] * 5 + [True]


def test_attempts_of_one_call_share_an_id():
    attempts = []
    run(scripted(E503, "a")[0], attempts)
    run(scripted("b")[0], attempts)
    assert [a["call_id"] for a in attempts] == [0, 0, 1]


def test_both_arms_get_the_same_policy_through_the_provider_chain(lab_home, monkeypatch):
    """Capture wraps every provider the factory builds, whatever the role (developer or reviewer)."""
    from ai_lab.config import load_settings
    from ai_lab.providers.factory import ProviderChain, ProviderFactory

    class Flaky(AIProvider):
        name = "flaky"

        def __init__(self):
            self.calls = 0

        async def generate(self, messages, model=None, system=None, tools=None, json_mode=False):
            self.calls += 1
            if self.calls % 2:
                raise E503
            return ProviderResponse("ok", "flaky", model)

    flaky = Flaky()
    builders = dict(ProviderFactory._builders)
    builders["flaky"] = lambda name, cfg: flaky
    monkeypatch.setattr(ProviderFactory, "_builders", builders)
    monkeypatch.setattr(b1, "RETRY_WAITS_S", (0, 0, 0, 0, 0))
    settings = load_settings(lab_home, overrides={"DEVELOPER_PROVIDER": "flaky", "DEVELOPER_MODEL": "m",
                                                  "REVIEWER_PROVIDER": "flaky", "REVIEWER_MODEL": "m",
                                                  "PROVIDER_FALLBACK_ENABLED": "false"})
    capture = b1.Capture()
    saved = capture.install()
    try:
        for role in ("developer", "reviewer"):
            assert asyncio.run(ProviderChain(role, settings).generate([{"role": "user", "content": "x"}])).text == "ok"
    finally:
        b1.Capture.uninstall(saved)
    by_role = {r: [a["retry"] for a in capture.attempts if a["role"] == r] for r in ("developer", "reviewer")}
    assert by_role == {"developer": [0, 1], "reviewer": [0, 1]}


def test_stability_gate(monkeypatch):
    t = time.time()

    def check(at, passed):
        return {"type": "stability", "epoch": at, "passed": passed}
    cases = [
        ([], False),
        ([check(t - 100, True)], False),                                   # only one check
        ([check(t - 1000, True), check(t - 100, True)], False),            # less than 30 min apart
        ([check(t - 2000, True), check(t - 100, True)], True),
        ([check(t - 2000, True), check(t - 100, False)], False),           # the latest failed
        ([check(t - 20000, True), check(t - 15000, True)], False),         # stale
    ]
    for entries, expected in cases:
        monkeypatch.setattr(b1, "ledger", lambda e=entries: e)
        assert b1.stability_ok()[0] is expected, entries


def test_a_run_that_exhausts_retries_is_an_infrastructure_failure():
    from types import SimpleNamespace
    state = SimpleNamespace(status="error", stop_reason="", errors=[
        {"message": "All providers failed for role 'developer': gemini: HTTP 503"}])
    assert b1.classify(state, None) == "infrastructure_failure"
