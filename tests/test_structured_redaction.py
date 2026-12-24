"""Secrets in structured data (logs, saved state, MCP tool arguments) are redacted value by value.

Found by an independent review (Codex) of H8: EventLog redacted the line AFTER json.dumps, which escapes quotes
(KEY = \\"value\\"), so assignment patterns no longer matched; StateStore saved model replies and exception messages
unredacted; MCP tool-call arguments left without redaction. All values are fake."""

import asyncio
import json
from types import SimpleNamespace

from conftest import ScriptedLLM, needs_git
from test_patches import _setup
from test_research import REWRITE

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.execution import Workspace
from ai_lab.mcp_client import McpTool
from ai_lab.observability import EventLog
from ai_lab.orchestrator import Orchestrator
from ai_lab.orchestrator.state import RunState, StateStore
from ai_lab.secret_guard import REDACTED, Redactor
from ai_lab.tools.base import ToolContext

VALUE = "real-value-987"            # not a configured secret, not a known token format
ASSIGNMENT = f'DB_PASSWORD = "{VALUE}"'


def test_redactor_value_walks_nested_structures():
    data = {"summary": ASSIGNMENT, "issues": [{"description": ASSIGNMENT}], "n": 3, "ok": True, "none": None}
    redacted = Redactor().value(data)
    assert VALUE not in json.dumps(redacted) and redacted["n"] == 3 and redacted["ok"] is True
    assert redacted["issues"][0]["description"] == f'DB_PASSWORD = "{REDACTED}"'


def test_event_log_redacts_before_json_escaping(tmp_path):
    log = EventLog(tmp_path, "run_1", Redactor())
    log.event("agents", "developer_result", agent="developer", result=ASSIGNMENT,
              error=f"provider said: {ASSIGNMENT}")
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.log"))
    assert VALUE not in text and REDACTED in text


def test_state_store_never_saves_secrets(tmp_path):
    store = StateStore(tmp_path, Redactor())
    state = RunState(run_id="run_1", goal="g", mode="autonomous")
    state.iterations.append({"developer": {"summary": ASSIGNMENT}, "review": {"summary": ASSIGNMENT}})
    state.record_error("ProviderError", f"HTTP 500: echoed {ASSIGNMENT}")
    store.save(state)
    saved = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.json"))
    assert VALUE not in saved and REDACTED in saved
    assert store.load().iterations[0]["developer"]["summary"] == f'DB_PASSWORD = "{REDACTED}"'


def test_mcp_tool_arguments_are_redacted_before_they_leave(tmp_path):
    sent = []
    connection = SimpleNamespace(config=SimpleNamespace(name="srv", read_only=["lookup"]),
                                 call=lambda name, arguments: sent.append((name, arguments)) or "ok")
    tool = McpTool(connection, {"name": "lookup", "inputSchema": {"properties": {"query": {}, "api_key": {}}}})
    ctx = ToolContext(Workspace(tmp_path), redactor=Redactor())
    asyncio.run(tool.execute({"query": ASSIGNMENT, "api_key": VALUE, "page": 2}, ctx))
    assert sent and VALUE not in json.dumps(sent) and sent[0][1]["page"] == 2


@needs_git
def test_a_reviewer_echoing_a_secret_never_lands_in_state_or_logs(lab_home):
    settings = _setup(lab_home, {"SECURITY_REVIEW": "off"})
    echo = json.dumps({"approved": True, "score": 8, "summary": f"fine; note {ASSIGNMENT}", "issues": []})
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([REWRITE])),
                        reviewer=ReviewerAgent(ScriptedLLM([echo])), out=lambda _: None)
    state = asyncio.run(orch.run("tidy calc", use_planner=False))
    assert state.status == "completed"
    stored = "".join(p.read_text(encoding="utf-8", errors="replace")
                     for p in [*settings.state_dir.rglob("*"), *settings.logs_dir.rglob("*")] if p.is_file())
    assert VALUE not in stored and "fine; note" in stored
