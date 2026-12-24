"""C1: patch editing, one checkpoint per iteration, pending work, rollback."""

import asyncio
import json
import subprocess

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent, parse_developer_output
from ai_lab.config import load_settings
from ai_lab.editing import Patch, apply_patch, content_hash, parse_patches
from ai_lab.errors import SandboxError
from ai_lab.execution import Workspace
from ai_lab.orchestrator import Orchestrator
from ai_lab.vcs import GitManager

ORIGINAL = "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n" + "# filler\n" * 150


REWRITE = "SUMMARY: rewrite\n<<<FILE: calc.py\n" + ORIGINAL.replace("a + b", "b + a") + "FILE>>>"


def patch_block(path, sha, *edits):
    body = "".join(f"<<<<<<< SEARCH\n{s}\n=======\n{r}\n>>>>>>> REPLACE\n" for s, r in edits)
    return f"<<<PATCH: {path} sha256:{sha}\n{body}PATCH>>>"


# ------------------------------------------------------------------ unit
def test_parse_and_apply(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("calc.py", ORIGINAL)
    text = "SUMMARY: x\n" + patch_block("calc.py", content_hash(ORIGINAL),
                                        ("def add(a, b):\n    return a + b", "def add(a, b):\n    return b + a"),
                                        ("    return a - b", "    return -(b - a)"))
    [patch] = parse_patches(text)
    assert patch.path == "calc.py" and len(patch.edits) == 2
    assert parse_developer_output(text).patches[0].path == "calc.py"
    result = apply_patch(ws, patch)
    assert result.ok and "return b + a" in ws.read_file("calc.py") and "-(b - a)" in ws.read_file("calc.py")


@pytest.mark.parametrize(("search", "reason"), [
    ("# filler", "ambiguous"),                 # 150 matches
    ("def mul(a, b):", "not found"),           # does not exist
    ("   ", "empty SEARCH"),
])
def test_bad_search_blocks_are_rejected_without_changes(tmp_path, search, reason):
    ws = Workspace(tmp_path)
    ws.write_file("calc.py", ORIGINAL)
    result = apply_patch(ws, Patch("calc.py", content_hash(ORIGINAL), [(search, "X")]))
    assert not result.ok and reason in result.reason
    assert ws.read_file("calc.py") == ORIGINAL  # all-or-nothing


def test_externally_modified_file_is_rejected(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("calc.py", ORIGINAL)
    seen = content_hash(ORIGINAL)
    ws.write_file("calc.py", ORIGINAL.replace("a + b", "a+b"))  # someone else edited it
    result = apply_patch(ws, Patch("calc.py", seen, [("def sub", "def subtract")]))
    assert not result.ok and "changed since you read it" in result.reason
    assert "def sub(" in ws.read_file("calc.py")
    no_hash = apply_patch(ws, Patch("calc.py", None, [("def sub", "def subtract")]))
    assert not no_hash.ok and "missing sha256" in no_hash.reason


def test_crlf_files_and_path_guard(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("win.py", "a = 1\r\nb = 2\r\n")
    ok = apply_patch(ws, Patch("win.py", content_hash("a = 1\r\nb = 2\r\n"), [("a = 1\nb = 2", "a = 3\nb = 4")]))
    assert ok.ok and ws.read_file("win.py") == "a = 3\r\nb = 4\r\n"
    for path in ("../x.py", ".env", "missing.py"):
        assert not apply_patch(ws, Patch(path, "abc", [("a", "b")])).ok


def test_delete_is_safe(tmp_path):
    ws = Workspace(tmp_path)
    ws.write_file("pkg/mod.py", "x = 1\n")
    for bad in ("pkg", "../outside.py", ".project/STATE.md"):
        with pytest.raises(SandboxError):
            ws.delete_file(bad)
    ws.delete_file("pkg/mod.py")
    assert not (tmp_path / "pkg" / "mod.py").exists() and (tmp_path / "pkg").is_dir()


# ------------------------------------------------------------ git helpers
def _commits(root):
    return subprocess.run(["git", "-C", str(root), "log", "--format=%s"], capture_output=True, text=True,
                          check=True).stdout.splitlines()


@needs_git
def test_restore_to_checkpoint_keeps_history(tmp_path):
    git = GitManager(tmp_path)
    git.ensure_repo()
    (tmp_path / "a.py").write_text("v1\n")
    sha = git.checkpoint("v1")
    (tmp_path / "a.py").write_text("broken\n")
    (tmp_path / "new.py").write_text("added later\n")
    git.checkpoint("later")
    before = _commits(tmp_path)
    result = git.restore_to(sha)
    assert (tmp_path / "a.py").read_text() == "v1\n" and not (tmp_path / "new.py").exists()
    assert result["removed"] == ["new.py"] and _commits(tmp_path) == before  # history untouched


# ------------------------------------------------------ orchestrator flow
APPROVE = json.dumps({"approved": True, "score": 8, "summary": "ok", "issues": []})
TEST_FILE = "<<<FILE: test_calc.py\nfrom calc import add, sub\n\ndef test_ops():\n    assert add(1, 2) == 3 and sub(3, 1) == 2\nFILE>>>"


def _setup(lab_home, extra=None, dirty=False):
    # Sub-homes (lab_home / "b") have no deterministic .env: pin the optional tools off explicitly,
    # otherwise RTK would run `python -m pytest` through the PATH `python` instead of sys.executable.
    overrides = {"PATCH_EDITING_ENABLED": "true", "SECURITY_REVIEW": "off", "MAX_ITERATIONS": "3",
                 "RTK_ENABLED": "false", "GRAPHIFY_ENABLED": "false", "ECC_ENABLED": "false"}
    overrides.update(extra or {})
    settings = load_settings(lab_home, mode="autonomous", overrides=overrides)
    git = GitManager(settings.workspace)
    git.ensure_repo()
    (settings.workspace / "calc.py").write_text(ORIGINAL, encoding="utf-8", newline="")
    git.checkpoint("initial")
    if dirty:
        (settings.workspace / "notes.md").write_text("user work in progress\n")
    return settings


def _run(settings, dev_replies, reviews=(APPROVE,)):
    dev = ScriptedLLM(list(dev_replies))
    orch = Orchestrator(settings, developer=DeveloperAgent(dev), reviewer=ReviewerAgent(ScriptedLLM(list(reviews))),
                        out=lambda _: None)
    return asyncio.run(orch.run("tidy calc", use_planner=False)), dev


@needs_git
def test_several_patches_one_checkpoint_per_iteration(lab_home):
    settings = _setup(lab_home)
    before = _commits(settings.workspace)
    reply = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL),
                                            ("    return a + b", "    return b + a"),
                                            ("    return a - b", "    return a - b  # difference")) + "\n" + TEST_FILE
    state, dev = _run(settings, [reply])
    assert state.status == "completed", state.stop_reason
    it = state.iterations[0]
    initial_sha = subprocess.run(["git", "-C", str(settings.workspace), "rev-list", "--max-parents=0", "HEAD"],
                                 capture_output=True, text=True, check=True).stdout.strip()
    assert it["pre_checkpoint"] == {"sha": initial_sha, "protected": []}  # clean tree: no extra commit
    assert it["patches"] == [{"path": "calc.py", "ok": True, "reason": "2 edit(s) applied"}]
    new = _commits(settings.workspace)[: len(_commits(settings.workspace)) - len(before)]
    assert not any("patch" in c.lower() for c in new)  # no commit per patch
    assert sum(c.startswith("ai-lab: tidy") for c in new) == 1  # exactly one iteration checkpoint
    assert "sha256:" in dev.calls[0]["messages"][0]["content"] and "PATCH" in dev.calls[0]["system"]


@needs_git
def test_pending_work_is_protected_or_refused(lab_home):
    reply = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL), ("    return a + b", "    return b + a")) \
            + "\n" + TEST_FILE
    state, _ = _run(_setup(lab_home, dirty=True), [reply])
    pre = state.iterations[0]["pre_checkpoint"]
    assert pre["protected"] == ["notes.md"] and "pre-iteration snapshot" in "\n".join(_commits(lab_home / "workspace" / "project"))
    refused, _ = _run(_setup(lab_home / "b", {"PRE_ITERATION_DIRTY": "refuse"}, dirty=True), [reply])
    assert refused.status == "error" and "uncommitted changes" in refused.stop_reason


@needs_git
def test_failed_patch_gets_one_repair_then_visible_error(lab_home):
    wrong = "SUMMARY: tidy\n" + patch_block("calc.py", "0000000000000000", ("    return a + b", "    return b + a")) \
            + "\n" + TEST_FILE
    fixed = "SUMMARY: fix\n" + patch_block("calc.py", content_hash(ORIGINAL), ("    return a + b", "    return b + a"))
    state, dev = _run(_setup(lab_home), [wrong, fixed])
    assert state.iterations[0]["patches"][0]["ok"] is True
    # failed but RESOLVED by the repair round -> does not block
    assert state.status == "completed" and state.iteration == 1 and state.iterations[0]["verdict"]["approved"]
    assert "PATCH REPAIR" in dev.calls[1]["messages"][0]["content"] and "changed since you read it" in dev.calls[1]["messages"][0]["content"]
    # Repair also fails -> the failure is recorded and shown, never applied in a degraded way.
    still_wrong = wrong.replace("SUMMARY: tidy", "SUMMARY: again")
    settings3 = _setup(lab_home / "c")
    rewrite = REWRITE
    state2, dev2 = _run(settings3, [wrong, still_wrong, rewrite], (APPROVE, APPROVE))
    first = state2.iterations[0]
    assert len(dev2.calls) == 3  # original + exactly one repair, then the next iteration
    # UNRESOLVED patch + Reviewer APPROVED -> FAIL (both the legacy verdict and the engine report)
    assert first["review"]["approved"] is True and first["verdict"]["approved"] is False
    assert any("unresolved patch" in r for r in first["verdict"]["reasons"])
    assert first["evaluation"]["status"] == "FAIL" and any("unresolved patch" in r for r in first["evaluation"]["reasons"])
    assert state2.status == "completed" and state2.iteration == 2
    assert first["patches"] == [{"path": "calc.py", "ok": False,
                                 "reason": first["patches"][0]["reason"]}]
    assert "changed since you read it" in first["patches"][0]["reason"]
    assert state2.iterations[1]["verdict"]["approved"] is True


@needs_git
def test_flag_off_keeps_behaviour_and_rejects_patches_visibly(lab_home):
    settings = _setup(lab_home, {"PATCH_EDITING_ENABLED": "false"})
    reply = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL), ("    return a + b", "    return b + a")) \
            + "\n" + TEST_FILE
    rewrite = REWRITE
    state, dev = _run(settings, [reply, rewrite], (APPROVE, APPROVE))
    assert "PATCH" not in dev.calls[0]["system"] and "sha256:" not in dev.calls[0]["messages"][0]["content"]
    it = state.iterations[0]
    assert "pre_checkpoint" not in it and it["patches"][0]["ok"] is False
    assert it["verdict"]["approved"] is False  # the rejected patch is unresolved -> blocks
    assert state.iteration == 2 and "return b + a" in (settings.workspace / "calc.py").read_text()
