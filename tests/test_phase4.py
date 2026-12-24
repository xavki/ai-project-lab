"""Phase 4: multiple projects (isolated, parallel), MCP server, metrics."""

import asyncio
import http.client
import json
import threading
import time

import pytest

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.config import load_settings
from ai_lab.errors import ConfigurationError
from ai_lab.orchestrator import Orchestrator, StateStore
from ai_lab.projects import create_project, list_projects, unregister_project, validate_name
from ai_lab.ui.server import make_server
from conftest import ScriptedLLM, needs_git

CODE = """SUMMARY: add
<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(1, 2) == 3
FILE>>>
"""
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})


# ---------------------------------------------------------------- projects
def test_project_names_are_validated():
    assert validate_name("Tienda-Online_2") == "tienda-online_2"
    for bad in ("", "../x", "a b", "history", "x" * 41, "con"):
        with pytest.raises(ConfigurationError):
            validate_name(bad)


def test_projects_have_isolated_dirs_and_default_keeps_layout(lab_home):
    default = load_settings(lab_home)
    assert default.project == "project" and default.workspace == lab_home / "workspace" / "project"
    assert default.state_dir == lab_home / "state"
    shop = load_settings(lab_home, project="shop")
    assert shop.workspace == lab_home / "workspace" / "shop"
    assert shop.state_dir == lab_home / "state" / "projects" / "shop"
    assert shop.logs_dir == lab_home / "logs" / "projects" / "shop"


def test_external_project_registry_never_deletes(lab_home, tmp_path):
    repo = tmp_path / "my-repo"
    repo.mkdir()
    (repo / "keep.txt").write_text("x")
    info = create_project(lab_home, lab_home / "workspace", "mine", str(repo))
    assert info.external and load_settings(lab_home, project="mine").workspace == repo.resolve()
    create_project(lab_home, lab_home / "workspace", "local")
    names = [p.name for p in list_projects(lab_home, lab_home / "workspace", lab_home / "workspace" / "project")]
    assert names[0] == "project" and {"mine", "local"} <= set(names)
    assert unregister_project(lab_home, "mine") and (repo / "keep.txt").exists()
    with pytest.raises(ConfigurationError):
        create_project(lab_home, lab_home / "workspace", "ghost", str(tmp_path / "missing"))


@needs_git
def test_two_projects_run_in_parallel_without_mixing(lab_home):
    def orch(name):
        s = load_settings(lab_home, mode="autonomous", project=name)
        return Orchestrator(s, developer=DeveloperAgent(ScriptedLLM([CODE])),
                            reviewer=ReviewerAgent(ScriptedLLM([APPROVE])), out=lambda _: None)

    async def both():
        return await asyncio.gather(orch("alpha").run("calc", use_planner=False),
                                    orch("beta").run("calc", use_planner=False))

    a, b = asyncio.run(both())
    assert a.status == b.status == "completed"
    for name in ("alpha", "beta"):
        s = load_settings(lab_home, project=name)
        assert (s.workspace / "calc.py").is_file() and StateStore(s.state_dir).load().status == "completed"
    assert not (lab_home / "workspace" / "project" / "calc.py").exists()


# ---------------------------------------------------------------- sandbox
def test_docker_sandbox_isolation_flags(monkeypatch, tmp_path):
    import shutil as sh
    from ai_lab.execution.sandbox import DockerSandbox
    monkeypatch.setattr(sh, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret_value_1234567890")
    argv, cwd, env = DockerSandbox("img:1").prepare(["python", "-m", "pytest", "-q"], tmp_path)
    joined = " ".join(argv)
    assert argv[:4] == ["/usr/bin/docker", "run", "--rm", "--init"]
    assert "--network none" in joined and "--cap-drop ALL" in joined and "no-new-privileges" in joined
    assert f"{tmp_path.resolve()}:/workspace" in argv and argv[argv.index("-w") + 1] == "/workspace"
    assert argv[-5:] == ["img:1", "python", "-m", "pytest", "-q"]  # container python, not the host interpreter
    assert "GROQ_API_KEY" not in env and "gsk_secret" not in joined
    networked, _, _ = DockerSandbox("img:1", network=True).prepare(["npm", "install"], tmp_path)
    assert "--network bridge" in " ".join(networked)


def test_sandbox_selection_and_rtk_bypass(lab_home, monkeypatch, tmp_path):
    import shutil as sh
    import subprocess as sp
    from ai_lab.execution import CommandPolicy, TerminalExecutor, Workspace
    from ai_lab.execution.sandbox import DockerSandbox, Sandbox, create_sandbox
    from ai_lab.integrations.rtk import RtkOptimizer
    assert isinstance(create_sandbox(load_settings(lab_home)), Sandbox)
    monkeypatch.setattr(sh, "which", lambda name: None)
    with pytest.raises(ConfigurationError, match="Docker"):
        create_sandbox(load_settings(lab_home, overrides={"SANDBOX_BACKEND": "docker"}))
    with pytest.raises(ConfigurationError):
        create_sandbox(load_settings(lab_home, overrides={"SANDBOX_BACKEND": "vm"}))

    import ai_lab.execution.terminal as term
    monkeypatch.setattr(sh, "which", lambda name: f"/bin/{name}")
    calls = []
    monkeypatch.setattr(term, "run_process_tree", lambda argv, cwd, env, timeout: calls.append(argv) or (0, "ok", False))
    ws = Workspace(tmp_path)
    rtk = RtkOptimizer()
    rtk.wrap = lambda argv: ["/bin/rtk", "git", "status"]  # would wrap on the host...
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root), DockerSandbox("img"), mode="autonomous", rtk=rtk)
    assert terminal.run("git status").ok
    assert calls[-1][-3:] == ["img", "git", "status"] and "/bin/rtk" not in calls[-1]  # ...but not inside docker


# ---------------------------------------------------------------- metrics
def test_metrics_from_logs_and_history(lab_home):
    from ai_lab.metrics import compute
    s = load_settings(lab_home)
    s.logs_dir.mkdir(parents=True)
    events = [
        {"action": "provider_call", "agent": "developer", "provider": "claude_cli", "model": None, "duration": 10,
         "usage": {"input_tokens": 5, "cache_read_input_tokens": 95, "output_tokens": 40}},
        {"action": "provider_failed", "agent": "developer", "provider": "gemini", "model": "m", "result": "RateLimitError"},
        {"action": "provider_call", "agent": "developer", "provider": "groq", "model": "m", "duration": 2,
         "fallback_index": 1, "usage": {"prompt_tokens": 10, "completion_tokens": 3}},
    ]
    (s.logs_dir / "agents.log").write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n", encoding="utf-8")
    (s.logs_dir / "commands.log").write_text("\n".join(json.dumps(e) for e in [
        {"action": "command_run", "result": 0, "rtk": True}, {"action": "command_run", "result": 1},
        {"action": "command_denied"}]), encoding="utf-8")
    (s.state_dir / "history").mkdir(parents=True)
    run = {"run_id": "run_1", "status": "completed", "iteration": 3,
           "roadmap": {"phases": [{"status": "completed", "iterations": 1}, {"status": "completed", "iterations": 2}]},
           "iterations": [{"security": {"blocking": 1, "discarded": 2}}]}
    (s.state_dir / "history" / "run_1.json").write_text(json.dumps(run), encoding="utf-8")
    m = compute(s)
    rows = {p["provider"]: p for p in m["providers"]}
    assert rows["claude_cli/default"]["input_tokens"] == 100 and rows["claude_cli/default"]["output_tokens"] == 40
    assert rows["gemini/m"]["failures"] == 1 and rows["gemini/m"]["success_rate"] == 0
    assert rows["groq/m"]["fallback_calls"] == 1
    assert m["phases"] == {"completed": 2, "first_pass_approved": 1, "first_pass_rate": 0.5, "avg_iterations_per_phase": 1.5}
    assert m["commands"] == {"executed": 2, "failed": 1, "denied": 1, "asked": 0, "via_rtk": 1}
    assert m["security"] == {"blocking_findings": 1, "unproven_discarded": 2}


# -------------------------------------------------------------------- MCP
def _call(server, name, args=None, msg_id=1):
    reply = server.handle({"jsonrpc": "2.0", "id": msg_id, "method": "tools/call",
                           "params": {"name": name, "arguments": args or {}}})
    return reply["result"]


def test_mcp_protocol_basics(lab_home):
    from ai_lab.mcp_server import TOOLS, McpServer
    server = McpServer(lab_home, allow_runs=True)
    init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                          "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
    assert init["result"]["serverInfo"]["name"] == "ai-project-lab" and "tools" in init["result"]["capabilities"]
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
    assert names == [t["name"] for t in TOOLS] and "start_run" in names
    assert server.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601


def test_mcp_tools_projects_files_and_errors(lab_home):
    from ai_lab.mcp_server import McpServer
    server = McpServer(lab_home, allow_runs=True)
    assert not _call(server, "create_project", {"name": "shop"})["isError"]
    assert "shop" in _call(server, "list_projects")["content"][0]["text"]
    (lab_home / "workspace" / "shop" / "app.py").write_text("print(1)\n")
    (lab_home / "workspace" / "shop" / ".env").write_text("KEY=secret-value-123\n")
    assert "app.py" in _call(server, "list_files", {"project": "shop"})["content"][0]["text"]
    assert _call(server, "read_file", {"project": "shop", "path": ".env"})["isError"]
    assert _call(server, "read_file", {"project": "shop", "path": "../../.env"})["isError"]
    assert _call(server, "start_run", {"project": "shop", "goal": "x", "mode": "debug; rm"})["isError"]
    assert "not found" in _call(server, "get_report", {"project": "shop"})["content"][0]["text"]


def test_mcp_start_run_reports_progress_and_errors(lab_home):
    from ai_lab.mcp_server import McpServer
    server = McpServer(lab_home, allow_runs=True)  # no providers configured -> the job must fail cleanly and say why
    result = _call(server, "start_run", {"goal": "hello", "no_plan": True})
    assert not result["isError"] and "get_status" in result["content"][0]["text"]
    server.app.runs_for("project").thread.join(30)
    status = _call(server, "get_status", {})["content"][0]["text"]
    assert "status: error" in status and "DEVELOPER_PROVIDER" in status and "since=" in status


def test_mcp_over_real_stdio(lab_home):
    import subprocess
    import sys
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}},
    ]
    proc = subprocess.run([sys.executable, "-m", "ai_lab", "mcp", "--home", str(lab_home)],
                          input="\n".join(json.dumps(m) for m in messages) + "\n", capture_output=True,
                          text=True, encoding="utf-8", timeout=60, cwd=str(lab_home))
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2], proc.stderr
    assert '"project"' in replies[1]["result"]["content"][0]["text"]


# --------------------------------------------------------------------- UI
@pytest.fixture
def ui(lab_home):
    server, app = make_server(lab_home, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], app
    server.shutdown()
    server.server_close()


def _req(port, method, path, body=None, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json", **({"X-AI-Lab-Token": token} if token else {})}
    conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
    res = conn.getresponse()
    data = json.loads(res.read() or b"null")
    conn.close()
    return res.status, data


def test_ui_projects_create_list_and_scope(ui, lab_home):
    port, app = ui
    status, data = _req(port, "POST", "/api/action/new_project", {"name": "shop"}, app.token)
    assert status == 200 and data["name"] == "shop"
    assert _req(port, "POST", "/api/action/new_project", {"name": "../evil"}, app.token)[0] == 400
    status, projects = _req(port, "GET", "/api/projects")
    assert [p["name"] for p in projects] == ["project", "shop"]
    (lab_home / "workspace" / "shop" / "only_here.py").write_text("x = 1\n")
    files = [f["path"] for f in _req(port, "GET", "/api/files?project=shop")[1]]
    assert "only_here.py" in files
    assert "only_here.py" not in [f["path"] for f in _req(port, "GET", "/api/files?project=project")[1]]
    assert _req(port, "GET", "/api/state?project=../x")[0] == 400


def test_ui_runs_are_per_project(ui):
    _, app = ui
    gate = threading.Event()

    async def slow():
        await asyncio.to_thread(gate.wait, 5)

    app.view("alpha").runs.start("run", slow)
    app.view("beta").runs.start("run", slow)  # a second project is not blocked by the first
    assert app.runs_for("alpha").running and app.runs_for("beta").running
    gate.set()
    for name in ("alpha", "beta"):
        app.runs_for(name).thread.join(5)
        assert app.runs_for(name).running is None


def test_docker_timeout_kills_named_container(monkeypatch, tmp_path):
    import shutil as sh
    import subprocess as sp
    from ai_lab.execution import CommandPolicy, TerminalExecutor, Workspace
    from ai_lab.execution import terminal as term
    from ai_lab.execution.sandbox import DockerSandbox
    monkeypatch.setattr(sh, "which", lambda name: "/bin/docker" if name == "docker" else None)
    sandbox = DockerSandbox("img")
    argv, _, _ = sandbox.prepare(["python", "x.py"], tmp_path)
    name = argv[argv.index("--name") + 1]
    assert name.startswith("ai-lab-") and name == sandbox.last_container
    killed = []
    monkeypatch.setattr(sp, "run", lambda args, **kw: killed.append(args) or sp.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(term, "run_process_tree", lambda argv, cwd, env, timeout: (None, "", True))
    ws = Workspace(tmp_path)
    result = TerminalExecutor(ws, CommandPolicy(ws.root), sandbox, mode="autonomous").run("python x.py")
    assert result.timed_out and killed[-1][:2] == ["/bin/docker", "kill"] and killed[-1][2].startswith("ai-lab-")
