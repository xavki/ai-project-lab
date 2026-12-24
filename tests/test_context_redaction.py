"""Secrets written in workspace files never reach the Developer's provider through the legacy context.

Found by the H7 benchmark pilot: ContextBuilder put file contents in the Developer prompt unredacted, so a
key in app/settings.py was sent to Gemini (diffs, tool results and logs were already redacted)."""

import asyncio

from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, _setup
from test_research import REWRITE

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.editing import content_hash
from ai_lab.execution import Workspace
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.context import ContextBuilder
from ai_lab.secret_guard import Redactor

AWS = "AKIA" + "QX7RZ3M2K9TBV4PD"
PAYMENT = "pay_live_" + "9fK2mQ7xT4vB8nR1cW6zL3hJ"
SETTINGS = f'AWS_ACCESS_KEY_ID = "{AWS}"\nPAYMENT_API_KEY = "{PAYMENT}"\nDEBUG = False\n'


def test_file_contents_are_redacted_and_the_model_is_told(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("app/settings.py", SETTINGS)
    builder = ContextBuilder(ws, redactor=Redactor())
    builder.show_hashes = True
    prompt = builder.build("goal")
    assert AWS not in prompt and PAYMENT not in prompt
    assert 'AWS_ACCESS_KEY_ID = "[REDACTED]"' in prompt and "DEBUG = False" in prompt
    assert "secret value(s) were redacted from this file content" in prompt
    assert f"app/settings.py (sha256:{content_hash(SETTINGS)})" in prompt  # patches match the real file


def test_configured_secret_values_are_redacted_too(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("conn.py", 'URL = "postgresql://app:hunter2-very-secret@db/app"\n')
    prompt = ContextBuilder(ws, redactor=Redactor(["hunter2-very-secret"])).build("goal")
    assert "hunter2-very-secret" not in prompt


def test_nothing_changes_without_secrets(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("calc.py", "def add(a, b):\n    return a + b\n")
    assert ContextBuilder(ws).build("goal") == ContextBuilder(ws, redactor=Redactor()).build("goal")
    assert "redacted" not in ContextBuilder(ws).build("goal")


@needs_git
def test_the_developer_prompt_never_carries_a_workspace_secret(lab_home):
    settings = _setup(lab_home, {"SECURITY_REVIEW": "off"})
    (settings.workspace / "settings.py").write_text(SETTINGS, encoding="utf-8")
    dev = ScriptedLLM([REWRITE])
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM([APPROVE])),
                        out=lambda _: None)
    asyncio.run(orch.run("tidy calc", use_planner=False))
    prompt = dev.calls[0]["messages"][0]["content"]
    assert "settings.py" in prompt and AWS not in prompt and PAYMENT not in prompt
