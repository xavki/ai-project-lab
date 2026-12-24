"""MCP client hardening: environment allow-list, absolute deadline, close and reap, orchestrator cleanup,
privileged external tools denied in dry-run and safe modes."""

import asyncio
import json
import sys
import time
from pathlib import Path

import pytest

from ai_lab.config import load_settings
from ai_lab.errors import ProviderError
from ai_lab.mcp_client import ENV_ALLOW, McpClient, McpServerConfig
from ai_lab.orchestrator import Orchestrator

SERVER = str(Path(__file__).with_name("fake_mcp_server.py"))


def fake(**kw):
    cfg = {"name": "fake", "command": sys.executable, "args": [SERVER], "allow": ["*"],
           "read_only": ["echo", "env", "noisy"], "timeout": 5}
    cfg.update(kw)
    return McpServerConfig(**cfg)


def test_external_server_does_not_inherit_host_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-for-the-server")
    monkeypatch.setenv("FORWARDED_TOKEN", "explicitly-forwarded")
    client = McpClient([fake(env=["FORWARDED_TOKEN"])])
    client.tools()
    names = set(json.loads(client.connections[0].call("env", {})))
    client.close()
    assert "GEMINI_API_KEY" not in names and "FORWARDED_TOKEN" in names
    assert {n.upper() for n in names} <= {"FORWARDED_TOKEN", *(n.upper() for n in ENV_ALLOW)}


def test_timeout_is_an_absolute_deadline():
    client = McpClient([fake(timeout=1)])
    client.tools()
    conn = client.connections[0]
    started = time.monotonic()
    with pytest.raises(Exception, match="timed out"):
        conn.call("noisy", {})  # prints a line every 0.1 s for 60 s
    assert time.monotonic() - started < 30  # generous for loaded machines; a reset deadline would take 60 s
    assert conn.proc.poll() is not None  # a stuck server is stopped, not reused
    client.close()


def test_close_terminates_and_reaps_the_server():
    client = McpClient([fake()])
    client.tools()
    conn = client.connections[0]
    assert conn.proc.poll() is None
    client.close()
    assert conn.proc.returncode is not None and conn.proc.stdin.closed and conn.proc.stdout.closed
    assert not conn._reader_thread.is_alive()
    assert client.connections == []
    conn.close()  # idempotent


def _mcp_orchestrator(lab_home, mode="autonomous", **extra):
    (lab_home / "mcp_servers.json").write_text(json.dumps({"servers": {"fake": {
        "command": sys.executable, "args": [SERVER], "allow": ["echo", "write_db"], "read_only": ["echo"]}}}))
    overrides = {"MCP_CLIENT_ENABLED": "true", "TOOL_AUTO_APPROVE": "mcp__fake__write_db", **extra}
    orch = Orchestrator(load_settings(lab_home, mode=mode, overrides=overrides), out=lambda _: None)
    orch.prepare("t")
    return orch


def test_orchestrator_closes_the_client_when_a_run_ends(lab_home, monkeypatch):
    orch = _mcp_orchestrator(lab_home)
    state = asyncio.run(orch.plan("goal", use_planner=False))
    assert state.status == "planned"
    orch._mcp_tools()
    conn = orch._mcp.connections[0]

    async def boom(*args, **kwargs):
        raise ProviderError("provider down", "fake")
    monkeypatch.setattr(orch, "_run_phase", boom)
    state.status = "running"
    assert asyncio.run(orch._execute(state)).status == "error"
    assert conn.proc.returncode is not None and orch._mcp is None


@pytest.mark.parametrize("mode", ["dry-run", "safe"])
def test_privileged_external_tools_denied_in_dry_run_and_safe_despite_auto_approve(lab_home, mode):
    orch = _mcp_orchestrator(lab_home, mode=mode)
    tools = {t.name: t for t in orch._mcp_tools()}
    assert orch._authorize_tool(tools["mcp__fake__write_db"], {}) is False
    orch.close_mcp()


def test_auto_approve_still_applies_in_autonomous_mode(lab_home):
    orch = _mcp_orchestrator(lab_home)
    tools = {t.name: t for t in orch._mcp_tools()}
    assert orch._authorize_tool(tools["mcp__fake__write_db"], {}) is True
    orch.close_mcp()


def test_a_stdout_flood_does_not_defeat_the_deadline():
    client = McpClient([fake(timeout=1)])
    client.tools()
    started = time.monotonic()
    with pytest.raises(Exception, match="timed out"):
        client.connections[0].call("flood", {})  # 60 s of nonstop output
    assert time.monotonic() - started < 30
    client.close()


def test_a_blocked_write_is_covered_by_the_deadline():
    client = McpClient([fake(timeout=2)])
    client.tools()
    conn = client.connections[0]
    assert conn.call("deaf", {}) == "deaf now"
    started = time.monotonic()
    with pytest.raises(Exception, match="timed out"):
        conn.call("echo", {"text": "x" * 4_000_000})  # far more than a pipe buffer: the write blocks
    assert time.monotonic() - started < 30  # the server stays deaf for 60 s
    client.close()


def test_close_does_not_hang_on_a_child_left_holding_stdout():
    client = McpClient([fake()])
    client.tools()
    conn = client.connections[0]
    child = int(conn.call("orphan", {}))
    time.sleep(0.5)  # the server has exited; its child still holds the stdout pipe
    started = time.monotonic()
    client.close()
    assert time.monotonic() - started < 30 and conn.proc.returncode is not None  # the child lives 60 s
    if sys.platform != "win32":  # POSIX: the process group is killed even after its leader exited
        import os
        time.sleep(0.5)
        with pytest.raises(OSError):
            os.kill(child, 0)


def test_a_reused_orchestrator_reconnects_after_close(lab_home):
    from conftest import ScriptedLLM

    from ai_lab.agents import DeveloperAgent
    (lab_home / "mcp_servers.json").write_text(json.dumps({"servers": {"fake": {
        "command": sys.executable, "args": [SERVER], "allow": ["echo"], "read_only": ["echo"]}}}))
    raw = ScriptedLLM([])
    orch = Orchestrator(load_settings(lab_home, overrides={"MCP_CLIENT_ENABLED": "true", "CONTEXT_MODE": "hybrid"}),
                        developer=DeveloperAgent(raw), out=lambda _: None)
    orch.prepare("t1")
    first = orch.developer.llm.registry
    orch.close_mcp()  # end of the first run
    assert orch._developer.llm is raw and not orch._developer._ai_lab_wrapped  # rebuilt on next access
    second = orch.developer.llm.registry
    assert second is not first and second.tools["mcp__fake__echo"].connection.proc.poll() is None
    result = asyncio.run(second.execute("mcp__fake__echo", {"text": "again"}))
    assert result.status == "ok" and "echo: again" in result.content
    orch.close_mcp()
