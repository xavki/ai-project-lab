"""H8.4: an empty or unusable Developer reply is an invalid_agent_response: it is retried (DEVELOPER_INVALID_RETRIES,
default 1) and, if it stays unusable, the phase FAILS. It is never a no-op that tests/review could approve.

Found by the H7 benchmark: gemini-flash-lite often answered with a SUMMARY and no change blocks; the first empty
reply went on to tests and review as if nothing had to change."""

import asyncio
import json
from typing import ClassVar

import pytest
from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, _setup
from test_research import REWRITE

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.errors import ProviderError, ProviderTimeoutError, ProviderUnavailableError
from ai_lab.metrics import _events
from ai_lab.orchestrator import Orchestrator
from ai_lab.providers.base import AIProvider, ProviderResponse
from ai_lab.providers.factory import ProviderChain, ProviderFactory

EMPTY = "SUMMARY: the code already looks right, nothing to change"
GARBAGE = "I would approach this by first looking at the tests."  # no SUMMARY and no blocks: unparseable
REJECT = json.dumps({"approved": False, "score": 4, "summary": "add a docstring", "issues": []})


def run(settings, dev_llm, reviews):
    reviewer = ScriptedLLM(list(reviews))
    orch = Orchestrator(settings, developer=DeveloperAgent(dev_llm), reviewer=ReviewerAgent(reviewer),
                        out=lambda _: None)
    return asyncio.run(orch.run("tidy calc", use_planner=False)), reviewer


def invalid_events(settings):
    return [e for e in _events(settings.logs_dir / "agents.log") if e.get("action") == "developer_invalid_response"]


@needs_git
def test_empty_once_is_retried_and_a_valid_reply_continues(lab_home):
    settings = _setup(lab_home)
    dev = ScriptedLLM([EMPTY, REWRITE])
    state, _ = run(settings, dev, [APPROVE])
    assert state.status == "completed" and len(state.iterations) == 1
    retry = state.iterations[0]["developer_retries"]
    assert retry == [{"provider": "fake", "model": "fake-1", "iteration": 1, "retry": 1,
                      "reason": "no changes: the reply has no FILE/PATCH/DELETE/COMMAND block"}]
    assert "YOUR PREVIOUS REPLY WAS UNUSABLE" in dev.calls[1]["messages"][0]["content"]
    event = invalid_events(settings)[0]
    assert (event["provider"], event["model"], event["iteration"], event["retry"]) == ("fake", "fake-1", 1, 1)


@needs_git
def test_empty_twice_fails_the_phase_without_tests_or_review(lab_home):
    settings = _setup(lab_home)
    state, reviewer = run(settings, ScriptedLLM([EMPTY, EMPTY]), [])
    assert state.status == "failed" and state.stop_reason.startswith("invalid_agent_response")
    assert "tests" not in state.iterations[0] and reviewer.calls == []
    assert len(invalid_events(settings)) == 2


@needs_git
def test_unparseable_reply_then_a_valid_one_continues(lab_home):
    settings = _setup(lab_home)
    dev = ScriptedLLM([GARBAGE, GARBAGE, REWRITE])  # the agent's own format retry, then the orchestrator's
    state, _ = run(settings, dev, [APPROVE])
    assert state.status == "completed"
    assert state.iterations[0]["developer_retries"][0]["reason"].startswith("unparseable reply")


@needs_git
def test_an_empty_reply_never_completes_a_phase_even_with_green_tests(lab_home):
    """Iteration 1 writes passing code but review asks for a change; an empty iteration 2 used to go on to
    green tests and an approving review: the phase completed with nothing done. Now it fails."""
    settings = _setup(lab_home)
    state, reviewer = run(settings, ScriptedLLM([REWRITE, EMPTY, EMPTY]), [REJECT, APPROVE])
    assert state.status == "failed" and len(reviewer.calls) == 1  # the APPROVE is never consumed
    assert state.stop_reason.startswith("invalid_agent_response")


class Seq(AIProvider):
    def __init__(self, name, replies):
        self.name, self.replies = name, list(replies)

    async def generate(self, messages, model=None, system=None, tools=None, json_mode=False):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ProviderResponse(reply, self.name, model)


class Factory(ProviderFactory):
    stubs: ClassVar[dict] = {}

    @classmethod
    def create(cls, provider_name, config):
        return cls.stubs[provider_name]


@needs_git
def test_fallback_provider_is_used_and_recorded(lab_home):
    settings = _setup(lab_home, {"DEVELOPER_PROVIDER": "a", "DEVELOPER_MODEL": "m", "DEVELOPER_FALLBACK": "b:m2",
                                 "PROVIDER_FALLBACK_ENABLED": "true"})
    Factory.stubs = {"a": Seq("a", [ProviderUnavailableError("down", "a")] * 3), "b": Seq("b", [EMPTY, REWRITE])}
    state, _ = run(settings, ProviderChain("developer", settings, factory=Factory), [APPROVE])
    assert state.status == "completed"
    assert state.iterations[0]["developer_retries"][0]["provider"] == "b"
    assert state.iterations[0]["developer"]["provider"] == "b"


@pytest.mark.parametrize(("retries", "replies", "calls"), [("0", [EMPTY], 1), ("2", [EMPTY, EMPTY, EMPTY], 3)])
@needs_git
def test_the_retry_limit_is_respected(lab_home, retries, replies, calls):
    settings = _setup(lab_home, {"DEVELOPER_INVALID_RETRIES": retries})
    dev = ScriptedLLM(replies + [REWRITE])  # a valid reply exists but must never be requested
    state, _ = run(settings, dev, [APPROVE])
    assert state.status == "failed" and len(dev.calls) == calls
    assert f"after {calls} attempt(s)" in state.stop_reason


# ------------------------------------------ H8 review: two distinct routes
class Counting(Seq):
    def __init__(self, name, replies):
        super().__init__(name, replies)
        self.calls = 0

    async def generate(self, *args, **kwargs):
        self.calls += 1
        return await super().generate(*args, **kwargs)


def chain_settings(lab_home, **extra):
    return _setup(lab_home, {"DEVELOPER_PROVIDER": "a", "DEVELOPER_MODEL": "m", "DEVELOPER_FALLBACK": "b:m2",
                             "PROVIDER_FALLBACK_ENABLED": "true", **extra})


@pytest.mark.parametrize("failure", [ProviderTimeoutError("timed out after 300s", "a"),
                                     ProviderError("HTTP 503: model overloaded", "a"),
                                     ProviderUnavailableError("cannot reach", "a")])
@needs_git
def test_route_1_provider_failure_uses_the_fallback_and_no_retry_budget(lab_home, failure):
    """timeout / 5xx / unavailable -> ProviderChain fallback (an infrastructure failure, not a bad answer)."""
    settings = chain_settings(lab_home)
    primary, fallback = Counting("a", [failure] * 3), Counting("b", [REWRITE])
    Factory.stubs = {"a": primary, "b": fallback}
    state, _ = run(settings, ProviderChain("developer", settings, factory=Factory), [APPROVE])
    assert state.status == "completed" and fallback.calls == 1
    assert state.iterations[0]["developer"]["provider"] == "b"
    assert "developer_retries" not in state.iterations[0]  # the retry budget was not touched


@needs_git
def test_route_2_empty_reply_consumes_retry_budget_without_switching_provider(lab_home):
    """successful provider call -> empty response -> INVALID -> retry budget -> same provider, no fallback."""
    settings = chain_settings(lab_home)
    primary, fallback = Counting("a", [EMPTY, REWRITE]), Counting("b", [REWRITE])
    Factory.stubs = {"a": primary, "b": fallback}
    state, _ = run(settings, ProviderChain("developer", settings, factory=Factory), [APPROVE])
    assert state.status == "completed" and primary.calls == 2 and fallback.calls == 0
    assert [r["provider"] for r in state.iterations[0]["developer_retries"]] == ["a"]


@needs_git
def test_route_2_exhausted_budget_fails_and_never_falls_back(lab_home):
    """retry budget exhausted -> phase FAILED, never PASS/COMPLETE, and the fallback is never asked."""
    settings = chain_settings(lab_home)
    primary, fallback = Counting("a", [EMPTY, EMPTY]), Counting("b", [REWRITE])
    Factory.stubs = {"a": primary, "b": fallback}
    state, reviewer = run(settings, ProviderChain("developer", settings, factory=Factory), [APPROVE])
    assert state.status == "failed" and state.stop_reason.startswith("invalid_agent_response")
    assert state.roadmap["phases"][0]["status"] == "failed" and reviewer.calls == []
    assert primary.calls == 2 and fallback.calls == 0
