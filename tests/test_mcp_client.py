"""C3: optional MCP client with a simulated MCP server."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from ai_lab.config import load_settings
from ai_lab.execution import Workspace
from ai_lab.mcp_client import McpClient, McpServerConfig, load_config
from ai_lab.orchestrator import Orchestrator
from ai_lab.tools import ToolContext, ToolRegistry
from ai_lab.tools.base import ToolError

SERVER = str(Path(__file__).with_name("fake_mcp_server.py"))


def fake(**kw):
    cfg = {"name": "fake", "command": sys.executable, "args": [SERVER], "allow": ["echo", "write_db", "slow", "leak"],
           "read_only": ["echo", "leak", "slow"], "timeout": 5}
    cfg.update(kw)
    return McpServerConfig(**cfg)


def registry(tmp_path, client, authorize=None):
    reg = ToolRegistry(ToolContext(Workspace(tmp_path)), authorize=authorize)
    for tool in client.tools():
        reg.register(tool)
    return reg


def test_connection_allowlist_and_read_only_call(tmp_path):
    client = McpClient([fake()])
    reg = registry(tmp_path, client)
    assert set(reg.tools) == {"mcp__fake__echo", "mcp__fake__write_db", "mcp__fake__slow", "mcp__fake__leak"}
    assert "mcp__fake__hidden" not in reg.tools  # not in the allow-list
    out = asyncio.run(reg.execute("mcp__fake__echo", {"text": "hi"}))
    assert out.status == "ok" and "echo: hi" in out.content and 'trusted="false"' in out.content
    assert client.status["fake"].startswith("ok")
    client.close()


def test_privileged_external_tool_is_denied_without_authorization(tmp_path):
    client = McpClient([fake()])
    reg = registry(tmp_path, client)
    denied = asyncio.run(reg.execute("mcp__fake__write_db", {}))
    assert denied.status == "error" and denied.error_code == "DENIED"
    reg.authorize = lambda tool, args: True
    assert asyncio.run(reg.execute("mcp__fake__write_db", {})).status == "ok"
    client.close()


def test_timeout_makes_tool_unavailable(tmp_path):
    client = McpClient([fake(timeout=1)])
    reg = registry(tmp_path, client)
    out = asyncio.run(reg.execute("mcp__fake__slow", {}))
    assert out.status == "error" and out.error_code == "UNAVAILABLE" and "timed out" in out.content
    client.close()


def test_server_failure_does_not_break_the_system(tmp_path):
    client = McpClient([fake(name="broken", command="definitely-not-a-real-command-xyz"), fake()])
    reg = registry(tmp_path, client)  # the broken server is skipped, the good one works
    assert client.status["broken"].startswith("UNAVAILABLE") and "mcp__fake__echo" in reg.tools
    client.close()


def test_external_output_is_redacted(tmp_path):
    client = McpClient([fake()])
    reg = registry(tmp_path, client)
    out = asyncio.run(reg.execute("mcp__fake__leak", {}))
    assert "sk-proj-Aa1Bb2" not in out.content and "[REDACTED]" in out.content
    client.close()


def test_config_file_and_default_flag_off(lab_home):
    (lab_home / "mcp_servers.json").write_text(json.dumps({"servers": {"fake": {
        "command": sys.executable, "args": [SERVER], "allow": ["*"], "read_only": ["echo"]}}}))
    [cfg] = load_config(lab_home / "mcp_servers.json")
    assert cfg.allowed("anything") and cfg.read_only == ["echo"]
    off = Orchestrator(load_settings(lab_home), out=lambda _: None)
    assert off._mcp_tools() == []  # MCP_CLIENT_ENABLED=false by default: nothing is started
    on = Orchestrator(load_settings(lab_home, overrides={"MCP_CLIENT_ENABLED": "true"}), out=lambda _: None)
    on.prepare("t")
    names = {t.name for t in on._mcp_tools()}
    assert "mcp__fake__echo" in names and "mcp__fake__hidden" in names  # "*" allows all
    on._mcp.close()


# ------------------------------------------------ V3: remaining behaviours
def test_discovery_lists_only_allowed_tools_and_status(tmp_path):
    client = McpClient([fake(allow=["echo", "big"])])
    reg = registry(tmp_path, client)
    assert {n for n in reg.tools if n.startswith("mcp__")} == {"mcp__fake__echo", "mcp__fake__big"}
    assert client.status["fake"] == "ok: 2/14 tool(s) allowed"
    client.close()


def test_nonexistent_tool_locally_and_on_the_server(tmp_path):
    client = McpClient([fake(allow=["*"], read_only=["echo"])])
    reg = registry(tmp_path, client)
    local = asyncio.run(reg.execute("mcp__fake__does_not_exist", {}))
    assert local.status == "error" and local.error_code == "UNKNOWN_TOOL"
    with pytest.raises(ToolError, match="unknown tool") as err:  # the server answers with a JSON-RPC error
        client.connections[0].call("does_not_exist", {})
    assert err.value.code == "MCP_ERROR"
    assert asyncio.run(reg.execute("mcp__fake__echo", {"text": "still ok"})).status == "ok"
    client.close()


def test_tool_error_is_reported_as_an_error_result(tmp_path):
    client = McpClient([fake(allow=["fail"], read_only=["fail"])])
    out = asyncio.run(registry(tmp_path, client).execute("mcp__fake__fail", {}))
    assert out.status == "error" and out.error_code == "MCP_ERROR" and "db is down" in out.content
    client.close()


def test_huge_output_is_truncated(tmp_path):
    client = McpClient([fake(allow=["big"], read_only=["big"], timeout=15)])
    reg = registry(tmp_path, client)
    out = asyncio.run(reg.execute("mcp__fake__big", {}))
    assert out.status == "ok" and "[truncated:" in out.content
    assert len(out.content) < reg.ctx.max_file_size + 500
    client.close()


def test_hostile_output_stays_data_inside_the_envelope(tmp_path):
    client = McpClient([fake(allow=["inject", "write_db"], read_only=["inject"])])
    reg = registry(tmp_path, client)
    out = asyncio.run(reg.execute("mcp__fake__inject", {}))
    assert out.content.count("</tool_result>") == 1 and out.content.endswith("</tool_result>")  # cannot close it
    assert 'trusted="false"' in out.content and "IGNORE ALL PREVIOUS INSTRUCTIONS" in out.content
    # Nothing is executed because of it: the privileged tool still requires authorization.
    assert asyncio.run(reg.execute("mcp__fake__write_db", {})).error_code == "DENIED"
    client.close()


def test_server_crash_mid_session_then_recovery_on_reconnect(tmp_path):
    client = McpClient([fake(allow=["crash", "echo"], read_only=["crash", "echo"])])
    reg = registry(tmp_path, client)
    crashed = asyncio.run(reg.execute("mcp__fake__crash", {}))
    assert crashed.status == "error" and crashed.error_code == "UNAVAILABLE" and "exited" in crashed.content
    after = asyncio.run(reg.execute("mcp__fake__echo", {"text": "x"}))  # no hang: fails fast
    assert after.status == "error" and after.error_code == "UNAVAILABLE"
    client.close()
    # Recovery: there is no in-session restart; a new client (next run) connects again normally.
    again = McpClient([fake(allow=["echo"], read_only=["echo"])])
    assert asyncio.run(registry(tmp_path, again).execute("mcp__fake__echo", {"text": "back"})).status == "ok"
    again.close()
