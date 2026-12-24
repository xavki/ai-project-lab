""".graphifyignore and other AI Project Lab infrastructure artifacts are not "pending user work",
but a user edit to them is never hidden (E0.2)."""

import asyncio
import subprocess

import pytest
from conftest import ScriptedLLM, needs_git
from test_patches import APPROVE, ORIGINAL, TEST_FILE, _commits, _setup, patch_block

from ai_lab.agents import DeveloperAgent, ReviewerAgent
from ai_lab.editing import content_hash
from ai_lab.execution import Workspace
from ai_lab.integrations import graphify as graphify_module
from ai_lab.integrations.graphify import IGNORE_FILE, IGNORED, GraphifyKnowledge
from ai_lab.orchestrator import Orchestrator
from ai_lab.vcs import GitManager
from ai_lab.vcs.infra import InfraArtifacts


@pytest.fixture
def fake_graphify(monkeypatch):
    """The real GraphifyKnowledge (so the real .graphifyignore handling runs) without the graphify binary."""
    monkeypatch.setattr(graphify_module.shutil, "which", lambda name, path=None: "/fake/graphify")
    monkeypatch.setattr(GraphifyKnowledge, "_run", lambda self, *args: "")


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


# ------------------------------------------------------------------ unit
def test_generated_file_is_infrastructure_until_the_user_edits_it(tmp_path, fake_graphify):
    (tmp_path / "app.py").write_text("x = 1\n")
    GraphifyKnowledge(Workspace(tmp_path)).refresh()  # creates .graphifyignore
    infra = InfraArtifacts(tmp_path)
    assert (tmp_path / IGNORE_FILE).read_text().splitlines() == list(IGNORED)
    assert infra.is_generated(IGNORE_FILE) and infra.is_infrastructure(IGNORE_FILE)
    assert infra.is_infrastructure(".project/STATE.md") and not infra.is_infrastructure("app.py")
    (tmp_path / IGNORE_FILE).write_text(".project/\ngraphify-out/\nsecrets/\n")  # user edit
    assert not infra.is_generated(IGNORE_FILE)


def test_graphify_updating_its_own_file_stays_infrastructure(tmp_path, fake_graphify):
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / IGNORE_FILE).write_text(".project/\n")  # an older version that WE generated
    InfraArtifacts(tmp_path).record(IGNORE_FILE)
    GraphifyKnowledge(Workspace(tmp_path)).refresh()  # modification by Graphify: adds graphify-out/
    assert (tmp_path / IGNORE_FILE).read_text().splitlines() == list(IGNORED)
    assert InfraArtifacts(tmp_path).is_generated(IGNORE_FILE)


def test_graphify_never_adopts_a_file_the_user_edited(tmp_path, fake_graphify):
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / IGNORE_FILE).write_text("docs/\n")  # the user's own file
    GraphifyKnowledge(Workspace(tmp_path)).refresh()
    assert (tmp_path / IGNORE_FILE).read_text().splitlines() == ["docs/", *IGNORED]  # lines added...
    assert not InfraArtifacts(tmp_path).is_generated(IGNORE_FILE)  # ...but it remains a user change


# --------------------------------------------------------- orchestrator
def _run(settings, replies, reviews=(APPROVE, APPROVE)):
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM(list(replies))),
                        reviewer=ReviewerAgent(ScriptedLLM(list(reviews))), out=lambda _: None)
    return asyncio.run(orch.run("tidy calc", use_planner=False))


REPLY = ("SUMMARY: tidy\n" + patch_block("calc.py", content_hash(ORIGINAL), ("    return a + b", "    return b + a"))
         + "\n" + TEST_FILE)


@needs_git
def test_graphify_artifact_does_not_create_an_extra_checkpoint(lab_home, fake_graphify):
    settings = _setup(lab_home, {"GRAPHIFY_ENABLED": "true"})  # clean tree, patch editing on
    ws = settings.workspace
    before = _commits(ws)
    state = _run(settings, [REPLY])
    assert state.status == "completed", state.stop_reason
    it = state.iterations[0]
    assert it["pre_checkpoint"]["protected"] == []  # .graphifyignore is not pending user work
    new = _commits(ws)[: len(_commits(ws)) - len(before)]
    assert not any("pre-iteration snapshot" in c for c in new)
    # Still fully traceable: it went into the normal iteration checkpoint, and nothing is left uncommitted.
    iteration_sha = it["commit"]
    assert IGNORE_FILE in _git(ws, "show", "--name-only", "--format=", iteration_sha).split()
    assert _git(ws, "status", "--porcelain", "--", IGNORE_FILE) == ""
    assert _git(ws, "diff", "HEAD", "--", IGNORE_FILE) == ""


@needs_git
def test_a_user_edit_to_graphifyignore_stays_traceable(lab_home, fake_graphify):
    settings = _setup(lab_home, {"GRAPHIFY_ENABLED": "true"})
    ws = settings.workspace
    (ws / IGNORE_FILE).write_text("\n".join(IGNORED) + "\n")
    InfraArtifacts(ws).record(IGNORE_FILE)
    GitManager(ws).checkpoint("graphify ignore generated earlier")
    (ws / IGNORE_FILE).write_text("\n".join(IGNORED) + "\nvendor/\n")  # the user's change, uncommitted
    assert "vendor/" in _git(ws, "diff", "--", IGNORE_FILE)  # visible in git diff
    state = _run(settings, [REPLY])
    pre = state.iterations[0]["pre_checkpoint"]
    assert pre["protected"] == [IGNORE_FILE]  # treated as pending user work: protected before any mutation
    snapshot = _git(ws, "show", f"{pre['sha']}:{IGNORE_FILE}")
    assert "vendor/" in snapshot  # the user's version is in history
    assert any("pre-iteration snapshot" in c for c in _commits(ws))
    assert "vendor/" in (ws / IGNORE_FILE).read_text()  # never reverted


@needs_git
def test_default_behaviour_without_graphify_is_unchanged(lab_home):
    settings = _setup(lab_home, dirty=True)  # GRAPHIFY disabled (lab_home .env), a user file pending
    state = _run(settings, [REPLY])
    assert state.iterations[0]["pre_checkpoint"]["protected"] == ["notes.md"]
    assert not (settings.workspace / IGNORE_FILE).exists()
