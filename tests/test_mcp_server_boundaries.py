"""MCP server hardening: outbound redaction, read-only by default, strict approvals, report containment."""

import json
import os
import sys
from pathlib import Path

import pytest

from ai_lab.mcp_server import WRITE_TOOLS, McpServer

TOKEN = "sk-proj-Aa1Bb2Cc3Dd4Ee5Ff6Gg7Hh8"


def _call(server, name, args=None):
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": args or {}}})
    return reply["result"]


def _text(result):
    return result["content"][0]["text"]


def _project(lab_home):
    server = McpServer(lab_home, allow_runs=True)
    assert not _call(server, "create_project", {"name": "shop"})["isError"]
    return lab_home / "workspace" / "shop"


# ------------------------------------------------------------------ server
def test_server_is_read_only_by_default(lab_home):
    server = McpServer(lab_home)
    listed = {t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    assert listed and not listed & WRITE_TOOLS and "read_file" in listed
    assert {"start_run", "approve", "resume", "stop", "create_project"} == WRITE_TOOLS
    for name in WRITE_TOOLS:
        result = _call(server, name, {"goal": "x", "name": "p", "id": 1, "approved": True})
        assert result["isError"] and "read-only" in _text(result), name
    assert server.app.runs_for("project").running is None  # nothing was started


def test_runs_are_opt_in_by_setting_or_flag(lab_home):
    with open(lab_home / ".env", "a", encoding="utf-8") as env:
        env.write("MCP_SERVER_ALLOW_RUNS=true\n")
    assert McpServer(lab_home).allow_runs is True
    assert McpServer(lab_home, allow_runs=False).allow_runs is False


def test_every_server_output_is_redacted(lab_home):
    with open(lab_home / ".env", "a", encoding="utf-8") as env:
        env.write("MY_SERVICE_TOKEN=plain-value-without-pattern-42\n")
    ws = _project(lab_home)
    server = McpServer(lab_home)
    (ws / "app.py").write_text(f'API_KEY = "{TOKEN}"\nOTHER = "plain-value-without-pattern-42"\n', encoding="utf-8")
    text = _text(_call(server, "read_file", {"project": "shop", "path": "app.py"}))
    assert TOKEN not in text and "plain-value-without-pattern-42" not in text and "[REDACTED]" in text
    (ws / ".project").mkdir()
    (ws / ".project" / "REPORT.md").write_text(f"connection: postgres://u:{TOKEN}@db/x\n", encoding="utf-8")
    assert TOKEN not in _text(_call(server, "get_report", {"project": "shop"}))
    server.app.runs_for("shop").emit(f"developer printed {TOKEN}")  # progress lines
    assert TOKEN not in _text(_call(server, "get_status", {"project": "shop"}))
    error = _call(server, "read_file", {"project": "shop", "path": f"../{TOKEN}"})
    assert error["isError"] and TOKEN not in _text(error)
    crash = server.handle({"jsonrpc": "2.0", "id": 2, "method": TOKEN})
    assert TOKEN not in json.dumps(crash)


def test_approved_must_be_a_json_boolean(lab_home):
    server = McpServer(lab_home, allow_runs=True)
    answers = []
    server.app.runs_for("project").answer = lambda pid, approved: answers.append(approved) or True
    for value in ("false", "true", 0, 1, None, "no"):
        result = _call(server, "approve", {"id": 1, "approved": value})
        assert result["isError"] and "boolean" in _text(result), value
    assert answers == []
    assert not _call(server, "approve", {"id": 1, "approved": False})["isError"]
    assert answers == [False]


def test_ui_approve_action_requires_a_json_boolean(lab_home):
    from ai_lab.errors import ConfigurationError
    view = McpServer(lab_home).app.view("project")
    answers = []
    view.runs.answer = lambda pid, approved: answers.append(approved) or True
    for value in ("false", "true", 1, None):
        with pytest.raises(ConfigurationError, match="boolean"):
            view.action("approve", {"id": 1, "approved": value})
    assert answers == []  # an invalid value does not consume the pending approval
    view.action("approve", {"id": 1, "approved": True})
    view.action("approve", {"id": 1, "approved": False})
    assert answers == [True, False]


def _link(link: Path, target: Path, *, required: bool = True) -> bool:
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
    except OSError:
        if sys.platform == "win32" and target.is_dir():
            import _winapi  # directory junctions need no privilege on Windows
            _winapi.CreateJunction(str(target), str(link))
        elif required:
            pytest.skip("cannot create symlinks here")
        else:
            return False
    return True


def test_reports_cannot_escape_the_workspace(lab_home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "stolen.md").write_text("OUTSIDE CONTENT", encoding="utf-8")
    ws = _project(lab_home)
    (ws / ".project" / "phases").mkdir(parents=True)
    (ws / ".project" / "STATE.md").write_text("inside", encoding="utf-8")
    _link(ws / ".project" / "phases" / "linked", outside)  # a directory link inside .project
    # File symlinks may need a privilege on Windows; the directory case above always runs.
    _link(ws / ".project" / "file.md", outside / "stolen.md", required=False)
    view = McpServer(lab_home).app.view("shop")
    docs = view.project_docs()
    assert docs == {"STATE.md": "inside"}
    assert "OUTSIDE" not in json.dumps(docs)


def test_a_linked_project_directory_is_not_read(lab_home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "REPORT.md").write_text("OUTSIDE CONTENT", encoding="utf-8")
    ws = _project(lab_home)
    _link(ws / ".project", outside)
    assert McpServer(lab_home).app.view("shop").project_docs() == {}
