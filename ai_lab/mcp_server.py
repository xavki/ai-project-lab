"""MCP server (stdio, JSON-RPC 2.0): drive AI Project Lab from any MCP client.

Claude Code, Gemini CLI or any other MCP client can create projects, start
runs, follow progress, answer approvals and read results. It is a thin adapter
over the same per-project layer as the web UI (ui.server.LabUI), so runs are
executed in background threads of this process and survive between tool calls.
Standard library only; stdout carries protocol messages exclusively.

Boundaries:
- read-only by default: the tools with effects or cost (WRITE_TOOLS) are neither listed nor callable unless the
  server is started with --allow-runs or MCP_SERVER_ALLOW_RUNS=true;
- every outgoing message (results, errors, progress) goes through the Redactor: file contents and logs can hold
  secrets that protected-path checks alone do not catch.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__
from .config import load_settings
from .errors import AILabError
from .secret_guard import Redactor
from .ui.server import LabUI

PROTOCOL_VERSION = "2025-06-18"
MODES = ("autonomous", "interactive", "safe", "dry-run")

_project = {"type": "string", "description": "Project name (default: 'project'). See list_projects."}
TOOLS: list[dict] = [
    {"name": "list_projects", "description": "List AI Project Lab projects with their status.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "create_project", "description": "Create a new, empty project (its own workspace and git repo).",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "start_run",
     "description": ("Start work on a goal in the background: the planner splits it into phases and the agents "
                     "develop, test, review and verify each phase. Returns immediately; follow it with get_status. "
                     "Set plan_only=true to only create the plan, and execute_plan=true to execute an existing plan."),
     "inputSchema": {"type": "object", "properties": {
         "goal": {"type": "string", "description": "What to build or change, with requirements and constraints."},
         "project": _project,
         "mode": {"type": "string", "enum": list(MODES),
                  "description": "autonomous (default): rejects commands that need approval; interactive: they "
                                 "wait for the approve tool; safe: strictest; dry-run: writes nothing."},
         "no_plan": {"type": "boolean", "description": "Skip the planner (single phase)."},
         "plan_only": {"type": "boolean"}, "execute_plan": {"type": "boolean"}}}},
    {"name": "get_status",
     "description": "Status of the project's current run: phases, iterations, pending approval and new log lines.",
     "inputSchema": {"type": "object", "properties": {
         "project": _project,
         "since": {"type": "integer", "description": "Return log lines after this sequence number (from a previous call)."}}}},
    {"name": "approve", "description": "Answer a pending command approval (interactive mode).",
     "inputSchema": {"type": "object", "properties": {"project": _project, "id": {"type": "integer"},
                                                      "approved": {"type": "boolean"}}, "required": ["id", "approved"]}},
    {"name": "stop", "description": "Ask the project's run to stop before its next iteration.",
     "inputSchema": {"type": "object", "properties": {"project": _project}}},
    {"name": "resume", "description": "Resume the project's last run (after stop, error, quota limit or a failed phase).",
     "inputSchema": {"type": "object", "properties": {"project": _project,
                                                      "mode": {"type": "string", "enum": list(MODES)}}}},
    {"name": "get_report",
     "description": "Plan and results: REPORT.md (final verification), ROADMAP.md, STATE.md or a phase document.",
     "inputSchema": {"type": "object", "properties": {"project": _project, "document": {
         "type": "string", "description": "e.g. REPORT.md, ROADMAP.md, phases/01-x/VERIFICATION.md (default: REPORT.md or STATE.md)"}}}},
    {"name": "list_files", "description": "Files of the project's workspace.",
     "inputSchema": {"type": "object", "properties": {"project": _project}}},
    {"name": "read_file", "description": "Read one file of the project (secrets are never returned).",
     "inputSchema": {"type": "object", "properties": {"project": _project, "path": {"type": "string"}}, "required": ["path"]}},
    {"name": "get_metrics", "description": "Usage and quality metrics: runs, first-pass approval, providers "
                                            "(calls, failures, latency, tokens), commands and security.",
     "inputSchema": {"type": "object", "properties": {"project": _project}}},
    {"name": "ask_code", "description": "Ask about the project's code structure (Graphify or repo map).",
     "inputSchema": {"type": "object", "properties": {"project": _project, "question": {"type": "string"}},
                     "required": ["question"]}},
]
# Tools that change state or spend provider quota: opt-in (--allow-runs / MCP_SERVER_ALLOW_RUNS=true).
WRITE_TOOLS = frozenset({"create_project", "start_run", "approve", "stop", "resume"})


class McpServer:
    def __init__(self, home: Path | None, *, allow_runs: bool | None = None):
        self.app = LabUI(home)
        settings = load_settings(home)
        self.allow_runs = settings.mcp_server_allow_runs if allow_runs is None else allow_runs
        self.redactor = Redactor(settings.secret_values())
        self._write_lock = threading.Lock()

    def tools(self) -> list[dict]:
        return [t for t in TOOLS if self.allow_runs or t["name"] not in WRITE_TOOLS]

    # ------------------------------------------------------------------ tools
    def call(self, name: str, args: dict[str, Any]) -> str:
        if name in WRITE_TOOLS and not self.allow_runs:
            raise AILabError(f"'{name}' is disabled: this MCP server is read-only. Start it with --allow-runs "
                             "(or MCP_SERVER_ALLOW_RUNS=true) to allow runs, approvals and other changes")
        project = args.get("project")
        view = self.app.view(project) if name not in ("list_projects", "create_project") else None
        if name == "list_projects":
            return json.dumps(self.app.projects(), ensure_ascii=False, indent=1)
        if name == "create_project":
            return json.dumps(self.app.new_project(str(args.get("name", ""))))
        mode = args.get("mode") or "autonomous"
        if mode not in MODES:
            raise AILabError(f"invalid mode {mode!r}")
        if name == "start_run":
            if args.get("execute_plan"):
                view.action("execute", {"mode": mode})
                return f"Executing the saved plan of '{view.project}'. Follow it with get_status."
            action = "plan" if args.get("plan_only") else "run"
            view.action(action, {"goal": args.get("goal", ""), "mode": mode, "no_plan": bool(args.get("no_plan"))})
            return (f"Started {'planning' if action == 'plan' else 'run'} in project '{view.project}' (mode {mode}). "
                    "Call get_status to follow progress.")
        if name == "get_status":
            return self._status(view, int(args.get("since") or 0))
        if name == "approve":
            approved = args.get("approved")
            if not isinstance(approved, bool):  # bool("false") is True: only a JSON boolean is an answer
                raise AILabError("'approved' must be a JSON boolean (true or false)")
            view.action("approve", {"id": args.get("id"), "approved": approved})
            return "answered"
        if name == "stop":
            view.action("stop", {})
            return "stop requested"
        if name == "resume":
            view.action("resume", {"mode": mode})
            return f"Resuming the last run of '{view.project}'. Call get_status to follow progress."
        if name == "get_report":
            docs = view.project_docs()
            doc = args.get("document") or ("REPORT.md" if "REPORT.md" in docs else "STATE.md")
            if doc not in docs:
                return f"'{doc}' not found. Available: {', '.join(sorted(docs)) or 'none (no plan yet)'}"
            return docs[doc]
        if name == "list_files":
            return "\n".join(f["path"] for f in view.files()) or "(empty workspace)"
        if name == "read_file":
            text = view.file(str(args.get("path", "")))
            if text is None:
                raise AILabError("file not available (missing, binary or protected)")
            return text
        if name == "get_metrics":
            return json.dumps(view.metrics(), ensure_ascii=False, indent=1)
        if name == "ask_code":
            result = view.graph(str(args.get("question", "")))
            return (result["text"] or "(no structural context)") + (
                "\n\nRelevant files: " + ", ".join(result["files"]) if result["files"] else "")
        raise AILabError(f"unknown tool {name!r}")

    @staticmethod
    def _status(view, since: int) -> str:
        data = view.state()
        state = data.get("state")
        lines = view.runs.lines_since(since)
        out = [f"project: {view.project}", f"job running: {data['running'] or 'no'}"]
        if data.get("pending"):
            p = data["pending"]
            out.append(f"PENDING APPROVAL id={p['id']}: {p['question']}  -> answer with the approve tool")
        if state:
            out.append(f"run: {state['run_id']} | status: {state['status']}"
                       f"{' - ' + state['stop_reason'] if state.get('stop_reason') else ''} | "
                       f"iterations: {state['iteration']}")
            for phase in (state.get("roadmap") or {}).get("phases", []):
                out.append(f"  [{phase['status']}] {phase['id']}: {phase['title']}")
            evaluation = (state.get("iterations") or [{}])[-1].get("evaluation")
            if evaluation:
                out.append(f"last evaluation: {evaluation['status']} ({evaluation.get('mode')}) " + " ".join(
                    f"{c['name']}={c['status']}" for c in evaluation.get("checks", [])))
        if lines:
            out.append(f"log (next since={lines[-1][0]}):")
            out += [f"  {text}" for _, text in lines[-60:]]
        return "\n".join(out)

    # --------------------------------------------------------------- protocol
    def handle(self, message: dict) -> dict | None:
        method, msg_id = message.get("method"), message.get("id")
        if msg_id is None:  # notification (e.g. notifications/initialized)
            return None
        try:
            if method == "initialize":
                result = {"protocolVersion": message.get("params", {}).get("protocolVersion") or PROTOCOL_VERSION,
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "ai-project-lab", "version": __version__},
                          "instructions": ("Use start_run to give AI Project Lab a goal, then poll get_status "
                                           "(pass back 'since' to get only new log lines). get_report shows results."
                                           if self.allow_runs else
                                           "Read-only: list_projects, get_status, get_report, list_files, read_file, "
                                           "get_metrics and ask_code. Runs need the server started with --allow-runs.")}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                params = message.get("params") or {}
                try:
                    text = self.call(str(params.get("name")), params.get("arguments") or {})
                    result = {"content": [{"type": "text", "text": self.redactor(text)}], "isError": False}
                except AILabError as exc:
                    result = {"content": [{"type": "text", "text": self.redactor(f"error: {exc}")}], "isError": True}
            else:
                return {"jsonrpc": "2.0", "id": msg_id,
                        "error": {"code": -32601, "message": self.redactor(f"method not found: {method}")}}
        except Exception as exc:  # never crash the server on one bad request
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32603, "message": self.redactor(str(exc))}}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def serve(self, stdin: BinaryIO, stdout: BinaryIO) -> None:
        for raw in stdin:
            raw = raw.strip()
            if not raw:
                continue
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            else:
                reply = self.handle(message) if isinstance(message, dict) else None
            if reply is not None:
                with self._write_lock:
                    stdout.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
                    stdout.flush()


def serve_stdio(home: Path | None, *, allow_runs: bool | None = None) -> None:
    protocol_out = sys.stdout.buffer
    sys.stdout = sys.stderr  # any stray print must never corrupt the protocol stream
    McpServer(home, allow_runs=allow_runs).serve(sys.stdin.buffer, protocol_out)
