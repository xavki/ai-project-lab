"""Optional MCP client (MCP_CLIENT_ENABLED=false by default).

External MCP servers (browser, database, docs, GitHub, filesystem...) are
configured in `mcp_servers.json` (or MCP_CLIENT_CONFIG):

    {"servers": {"docs": {"command": "npx", "args": ["-y", "some-mcp-server"],
                          "allow": ["search_docs"], "read_only": ["search_docs"], "timeout": 30}}}

- only tools listed in `allow` are exposed ("*" = all, explicit opt-in);
- every external tool is PRIVILEGED (needs authorization) unless listed in `read_only`;
- each request has an absolute deadline (`timeout`); output goes through the ToolRegistry (redaction,
  truncation, untrusted envelope);
- the server process gets a minimal environment (ENV_ALLOW plus the variable names listed in its `env`), never
  the host's API keys by inheritance;
- `read_only` is a trust declaration about the external tool; in dry-run and safe modes the orchestrator denies
  every privileged external tool, whatever TOOL_AUTO_APPROVE says;
- a server that fails to start or dies makes its tools UNAVAILABLE; the rest of the system continues;
- close() terminates the server (its process tree) and reaps it; the orchestrator calls it when a run ends.
Standard library only (stdio JSON-RPC).
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from . import __version__
from .tools.base import Tool, ToolContext, ToolError

PROTOCOL_VERSION = "2025-06-18"
# Host variables an external server may need to start (paths, locale, Windows system dirs). Nothing else is
# inherited: a server that needs a token gets it only if its config lists the variable name in `env`.
ENV_ALLOW = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
             "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
             "PROGRAMFILES", "PROGRAMFILES(X86)", "LANG", "LC_ALL", "LC_CTYPE", "TERM")
CLOSE_GRACE_S = 5.0


def server_env(extra: list[str] | None = None) -> dict[str, str]:
    allowed = {name.upper() for name in (*ENV_ALLOW, *(extra or []))}
    return {key: value for key, value in os.environ.items() if key.upper() in allowed}


@dataclass
class McpServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    allow: list[str] = field(default_factory=list)
    read_only: list[str] = field(default_factory=list)
    timeout: float = 30.0
    env: list[str] = field(default_factory=list)  # host variable NAMES forwarded to this server (explicit opt-in)

    def allowed(self, tool: str) -> bool:
        return "*" in self.allow or tool in self.allow


def load_config(path: Path) -> list[McpServerConfig]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    servers = []
    for name, cfg in (data.get("servers") or {}).items():
        servers.append(McpServerConfig(name, str(cfg["command"]), [str(a) for a in cfg.get("args", [])],
                                       list(cfg.get("allow", [])), list(cfg.get("read_only", [])),
                                       float(cfg.get("timeout", 30)), [str(v) for v in cfg.get("env", [])]))
    return servers


class McpConnection:
    def __init__(self, config: McpServerConfig):
        self.config = config
        self.proc: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._id = 0
        self._lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None
        self.error: str | None = None

    def start(self) -> list[dict]:
        """Start the server, handshake and return its tool list. Raises ToolError on failure."""
        try:
            # Own process group/session, so close() can stop the whole tree (npx -> node ...).
            group: dict[str, Any] = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                                     if sys.platform == "win32" else {"start_new_session": True})
            self.proc = subprocess.Popen([self.config.command, *self.config.args], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                         encoding="utf-8", errors="replace", bufsize=1,
                                         env=server_env(self.config.env), **group)
        except OSError as exc:
            self.error = f"cannot start: {exc}"
            raise ToolError("UNAVAILABLE", f"MCP server '{self.config.name}' {self.error}") from None
        self._reader_thread = threading.Thread(target=self._reader, daemon=True)
        self._reader_thread.start()
        self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                     "clientInfo": {"name": "ai-project-lab", "version": __version__}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return list(self._request("tools/list", {}).get("tools", []))

    def _reader(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            for line in self.proc.stdout:
                self._lines.put(line)
        except (OSError, ValueError):  # pipe closed by close()
            pass
        self._lines.put(None)  # EOF: server died

    def _send(self, message: dict) -> None:
        if not self.proc or self.proc.poll() is not None or not self.proc.stdin:
            raise ToolError("UNAVAILABLE", f"MCP server '{self.config.name}' is not running")
        try:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise ToolError("UNAVAILABLE", f"MCP server '{self.config.name}': {exc}") from None

    def _request(self, method: str, params: dict) -> dict:
        """One request under an absolute deadline that covers sending and receiving: a flood of stdout lines does
        not extend it, and a watchdog stops the server if a write blocks (it stopped reading stdin)."""
        with self._lock:
            self._id += 1
            wanted = self._id
            deadline = time.monotonic() + self.config.timeout
            expired = threading.Event()

            def expire() -> None:
                expired.set()
                self.close()  # unblocks a write or read stuck on the server's pipes

            watchdog = threading.Timer(self.config.timeout, expire)
            watchdog.daemon = True
            watchdog.start()
            try:
                try:
                    self._send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params})
                except ToolError:
                    if expired.is_set():
                        raise self._timed_out(method) from None
                    raise
                while True:
                    remaining = deadline - time.monotonic()
                    if expired.is_set() or remaining <= 0:
                        raise self._timed_out(method)
                    try:
                        line = self._lines.get(timeout=remaining)
                    except queue.Empty:
                        raise self._timed_out(method) from None
                    if line is None:
                        if expired.is_set():
                            raise self._timed_out(method)
                        raise ToolError("UNAVAILABLE", f"MCP server '{self.config.name}' exited")
                    try:
                        message = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # noise on stdout
                    if not isinstance(message, dict) or message.get("id") != wanted:
                        continue
                    if "error" in message:
                        error = message["error"]
                        detail = error.get("message", error) if isinstance(error, dict) else error
                        raise ToolError("MCP_ERROR", str(detail)[:500])
                    return message.get("result") or {}
            finally:
                watchdog.cancel()

    def _timed_out(self, method: str) -> ToolError:
        self.close()  # a stuck server is not reused
        return ToolError("UNAVAILABLE", f"MCP server '{self.config.name}' timed out after "
                                        f"{self.config.timeout}s on {method}")

    def call(self, tool: str, arguments: dict) -> str:
        result = self._request("tools/call", {"name": tool, "arguments": arguments})
        text = "\n".join(str(c.get("text", "")) for c in result.get("content", []) if c.get("type") == "text")
        if result.get("isError"):
            raise ToolError("MCP_ERROR", text[:1000] or "tool reported an error")
        return text

    def close(self) -> None:
        """Stop the server and its children, reap it and release the pipes. Idempotent; never blocks for long.

        The process group is killed even if the server itself already exited (POSIX), so a child it left behind
        does not survive. stdout is closed only once the reader thread has finished: closing it while the reader
        is blocked on it (a surviving child still holding the pipe) would block this call."""
        proc = self.proc
        if proc is None:
            return
        _kill_tree(proc)
        try:
            proc.wait(timeout=CLOSE_GRACE_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=CLOSE_GRACE_S)
            except subprocess.TimeoutExpired:
                pass
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        reader = self._reader_thread
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=CLOSE_GRACE_S)
        if reader is None or not reader.is_alive():
            try:
                if proc.stdout:
                    proc.stdout.close()
            except OSError:
                pass


def _kill_tree(proc: subprocess.Popen) -> None:
    """POSIX: the whole process group (it outlives the leader). Windows: `taskkill /T` while the server is
    running (once it has exited its PID may be reused, so only the direct process is targeted)."""
    try:
        if sys.platform == "win32":
            if proc.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                               timeout=CLOSE_GRACE_S, check=False)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    if proc.poll() is None:
        proc.kill()


class McpTool(Tool):
    """An external MCP tool exposed through the ToolRegistry."""

    parameters: ClassVar[dict[str, dict]] = {}

    def __init__(self, connection: McpConnection, spec: dict):
        self.connection = connection
        self.remote_name = str(spec["name"])
        self.name = f"mcp__{connection.config.name}__{self.remote_name}"
        self.description = f"[external MCP: {connection.config.name}] {str(spec.get('description', ''))[:300]}"
        self.schema = spec.get("inputSchema") or {}
        self.privileged = self.remote_name not in connection.config.read_only

    def validate(self, arguments: Any) -> dict:
        if not isinstance(arguments, dict):
            raise ToolError("INVALID_ARGUMENTS", "'arguments' must be a JSON object")
        missing = [k for k in self.schema.get("required", []) if k not in arguments]
        if missing:
            raise ToolError("INVALID_ARGUMENTS", f"missing required argument(s): {', '.join(missing)}")
        return arguments

    def signature(self) -> str:
        props = ", ".join(self.schema.get("properties", {}))
        kind = "PRIVILEGED (needs authorization)" if self.privileged else "read-only"
        return f"- {self.name}({props}) [{kind}]: {self.description}"

    async def execute(self, arguments: dict, ctx: ToolContext) -> str:
        import asyncio
        # Arguments come from a model that only saw redacted content; still, nothing secret-looking leaves.
        return await asyncio.to_thread(self.connection.call, self.remote_name, ctx.redactor.value(arguments))


class McpClient:
    """Connects to configured servers once and returns the allowed tools. Failures never propagate."""

    def __init__(self, configs: list[McpServerConfig], log: Any = None):
        self.configs = configs
        self.log = log
        self.connections: list[McpConnection] = []
        self.status: dict[str, str] = {}

    def tools(self) -> list[Tool]:
        found: list[Tool] = []
        for config in self.configs:
            conn = McpConnection(config)
            try:
                specs = conn.start()
            except ToolError as exc:
                conn.close()
                self.status[config.name] = f"UNAVAILABLE: {exc}"
                if self.log:
                    self.log.event("agents", "mcp_server_unavailable", result=config.name, error=str(exc))
                continue
            self.connections.append(conn)
            allowed = [McpTool(conn, s) for s in specs if config.allowed(str(s.get("name")))]
            self.status[config.name] = f"ok: {len(allowed)}/{len(specs)} tool(s) allowed"
            found += allowed
        return found

    def close(self) -> None:
        for conn in self.connections:
            conn.close()
        self.connections = []
