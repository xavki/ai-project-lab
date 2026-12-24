"""V2: deterministic validation of patch editing on top of test_patches.py (simulated model replies)."""

import asyncio
import subprocess

from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, ORIGINAL, TEST_FILE, _commits, _setup, patch_block

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.editing import content_hash
from ai_lab.orchestrator import Orchestrator
from ai_lab.vcs import GitManager


def _show(root, rev, path):
    return subprocess.run(["git", "-C", str(root), "show", f"{rev}:{path}"], capture_output=True, text=True,
                          check=False).stdout


def _run(settings, dev_llm, reviews=(APPROVE,)):
    orch = Orchestrator(settings, developer=DeveloperAgent(dev_llm),
                        reviewer=ReviewerAgent(ScriptedLLM(list(reviews))), out=lambda _: None)
    return asyncio.run(orch.run("tidy calc", use_planner=False))


@needs_git
def test_create_modify_delete_in_one_iteration_one_checkpoint(lab_home):
    settings = _setup(lab_home)
    ws = settings.workspace
    (ws / "old.py").write_text("x = 1\n")
    GitManager(ws).checkpoint("add old.py")
    before = len(_commits(ws))
    reply = ("SUMMARY: create, modify, delete\n"
             + patch_block("calc.py", content_hash(ORIGINAL), ("    return a + b", "    return b + a"))
             + "\n<<<FILE: util.py\nHELLO = 'hi'\nFILE>>>\n<<<DELETE: old.py>>>\n" + TEST_FILE)
    state = _run(settings, ScriptedLLM([reply]))
    assert state.status == "completed", state.stop_reason
    assert "return b + a" in (ws / "calc.py").read_text() and (ws / "util.py").is_file() and not (ws / "old.py").exists()
    new = _commits(ws)[: len(_commits(ws)) - before]
    assert sum(c.startswith("ai-lab: create, modify, delete") for c in new) == 1  # one iteration checkpoint
    assert not any("pre-iteration" in c for c in new)  # clean tree: nothing to protect, no extra commit


@needs_git
def test_pre_checkpoint_is_taken_before_the_first_mutation_and_protects_user_work(lab_home):
    settings = _setup(lab_home, dirty=True)  # notes.md: uncommitted user work
    ws = settings.workspace
    reply = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL),
                                            ("    return a + b", "    return b + a")) + "\n" + TEST_FILE
    state = _run(settings, ScriptedLLM([reply]))
    pre = state.iterations[0]["pre_checkpoint"]
    assert pre["protected"] == ["notes.md"]
    # The snapshot has the user's work and the file exactly as it was BEFORE the developer touched it.
    assert _show(ws, pre["sha"], "notes.md") == "user work in progress\n"
    assert _show(ws, pre["sha"], "calc.py").replace("\r\n", "\n") == ORIGINAL
    assert "return b + a" in (ws / "calc.py").read_text()


@needs_git
def test_no_checkpoint_when_the_iteration_modifies_nothing(lab_home):
    settings = _setup(lab_home, dirty=True)
    ws = settings.workspace
    before = _commits(ws)
    empty = "SUMMARY: nothing to change"
    fix = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL),
                                          ("    return a + b", "    return b + a")) + "\n" + TEST_FILE
    # H8: the empty reply is retried inside the same iteration (it is never applied as a no-op)
    state = _run(settings, ScriptedLLM([empty, fix]))
    first = state.iterations[0]
    assert first["developer_retries"][0]["reason"].startswith("no changes")  # the empty reply mutated nothing
    assert first["pre_checkpoint"]["protected"] == ["notes.md"]  # taken once mutations come
    new = _commits(ws)[: len(_commits(ws)) - len(before)]
    assert sum("pre-iteration" in c for c in new) == 1  # exactly one snapshot in the whole run


class EditsWhileThinking(ScriptedLLM):
    """The user edits calc.py on disk while the model is producing its (now stale) patch."""

    def __init__(self, replies, path):
        super().__init__(replies)
        self.path = path

    async def generate(self, messages, system=None, json_mode=False):
        if len(self.calls) == 0:
            self.path.write_text(ORIGINAL.replace("def sub", "def subtract"), encoding="utf-8", newline="")
        return await super().generate(messages, system, json_mode)


@needs_git
def test_external_modification_is_never_overwritten_silently(lab_home):
    settings = _setup(lab_home)
    ws = settings.workspace
    external = ORIGINAL.replace("def sub", "def subtract")
    stale = "SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL),
                                            ("    return a + b", "    return b + a")) + "\n" + TEST_FILE.replace(
        "from calc import add, sub", "from calc import add, subtract as sub")
    # The repair round shows the CURRENT content (with the user's edit) and a patch based on it applies.
    repaired = "SUMMARY: repaired\n" + patch_block("calc.py", content_hash(external),
                                                   ("    return a + b", "    return b + a"))
    dev = EditsWhileThinking([stale, repaired], ws / "calc.py")
    state = _run(settings, dev)
    it = state.iterations[0]
    assert it["patches"] == [{"path": "calc.py", "ok": True, "reason": "1 edit(s) applied"}]
    assert "changed since you read it" in dev.calls[1]["messages"][0]["content"]
    assert content_hash(external) in dev.calls[1]["messages"][0]["content"]  # the model is shown the new version
    final = (ws / "calc.py").read_text()
    assert "def subtract" in final and "return b + a" in final  # both the user's edit and the change survive
    # The user's external edit was also protected in git before the iteration mutated anything.
    assert "def subtract" in _show(ws, it["pre_checkpoint"]["sha"], "calc.py")
