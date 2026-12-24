"""B3 harness: task validity, hidden-test isolation, fallback fairness, offline Free Team scoring, Claude hard cap,
no route to Gemini Paid, and the frozen decision rule. No network: providers and Claude CLI are simulated."""

from __future__ import annotations

import importlib.util
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "docs" / "benchmarks" / "b3" / "tasks"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


h = _load("b3_harness")
a = _load("b3_analyze")
v = _load("b3_validate_tasks")


def test_every_task_is_valid_and_isolated():
    """Amendment A2: the bug fails a visible test; reference passes all; a partial fix passes visible, fails hidden."""
    for task in sorted(TASKS.glob("T*")):
        result = v.validate_task(task)
        assert result["valid"], result
        assert not result["initial_visible"]["pass"] and result["naive_visible"]["pass"]
        assert result["reference_hidden"]["pass"] and not result["naive_hidden"]["pass"]
        assert not (task / "project" / h.HIDDEN_TEST).exists()


# ------------------------------------------------------------------ simulated campaign
class Sim:
    """Records what every model saw; returns scripted code for the Free Team."""

    def __init__(self, monkeypatch, tmp_path, *, patch_b: str | None):
        self.prompts: list[str] = []
        self.claude_seen: list[dict] = []
        self.patch_b = patch_b
        monkeypatch.setattr(h, "RUNS_DIR", tmp_path / "runs")
        monkeypatch.setattr(h, "call_groq", self.groq)
        monkeypatch.setattr(h, "call_gemini_free", self.gemini)
        monkeypatch.setattr(h, "run_claude", self.claude)

    def groq(self, creds, prompt):
        self.prompts.append(prompt)
        return h.Reply("<think>plan</think>```python\nprint('patch a')\n```", 10, 5, "stop", 0.1, h.GROQ_MODEL)

    def gemini(self, creds, prompt):
        self.prompts.append(prompt)
        if self.patch_b is None:
            raise TimeoutError("simulated")
        return h.Reply(f"```python\n{self.patch_b}```", 20, 6, "STOP", 0.1, h.GEMINI_FREE_MODEL)

    def claude(self, cwd, goal):
        files = sorted(p.relative_to(cwd).as_posix() for p in cwd.rglob("*") if p.is_file())
        self.claude_seen.append({"goal": goal, "files": files, "digest": h.workspace_digest(cwd)})
        return {"ok": True, "elapsed_s": 0.0}


CREDS = h.Credentials("gsk_test_groq", "free-test-key")


@pytest.fixture(autouse=True)
def _process_scoring(monkeypatch, request):
    """The campaign scores inside Docker; these tests use the process backend unless marked `docker`."""
    if "docker" not in request.keywords:
        monkeypatch.setattr(h, "SCORING_BACKEND", "process")


def _run(arm, task="T6"):
    return {"run_id": f"r-{arm}-{task}", "task_id": task, "arm": arm}


def _src(task, kind):
    return (TASKS / task / kind / h.TARGET_FILES[task]).read_text(encoding="utf-8")


def test_hidden_tests_never_reach_a_model(monkeypatch, tmp_path):
    sim = Sim(monkeypatch, tmp_path, patch_b="raise SystemExit(1)\n")  # visible gate fails -> fallback
    h.run_control(_run("CONTROL"), h.ClaudeBudget(0), [])
    h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    hidden = (TASKS / "T6" / "hidden" / h.HIDDEN_TEST).read_text(encoding="utf-8")
    marker = next(line for line in hidden.splitlines() if line.startswith("def test_"))
    assert sim.prompts and all(marker not in p and h.HIDDEN_TEST not in p for p in sim.prompts)
    assert len(sim.claude_seen) == 2
    assert all(h.HIDDEN_TEST not in seen["files"] for seen in sim.claude_seen)


def test_fallback_gets_exactly_what_control_gets(monkeypatch, tmp_path):
    sim = Sim(monkeypatch, tmp_path, patch_b="raise SystemExit(1)\n")
    control = h.run_control(_run("CONTROL"), h.ClaudeBudget(0), [])
    treatment = h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    assert treatment["escalated_to_claude"] and treatment["claude_calls"] == 1
    control_view, fallback_view = sim.claude_seen
    assert control_view == fallback_view  # same goal, same files, same bytes: no Free Team patch left behind
    assert control["initial_workspace_sha256"] == treatment["initial_workspace_sha256"] == fallback_view["digest"]
    assert control["claude_prompt_sha256"] == treatment["claude_prompt_sha256"]


def test_free_team_is_scored_offline_and_hidden_results_never_decide(monkeypatch, tmp_path):
    # Naive solution: passes the visible tests, fails the hidden ones -> NOT escalated (hidden does not decide).
    Sim(monkeypatch, tmp_path, patch_b=_src("T6", "naive"))
    naive = h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    assert naive["free_visible_pass"] and not naive["free_hidden_full_pass"]
    assert not naive["escalated_to_claude"] and naive["claude_calls"] == 0
    # Reference solution: Free Team Full Pass, no Claude.
    Sim(monkeypatch, tmp_path, patch_b=_src("T6", "reference"))
    ref = h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    assert ref["free_hidden_full_pass"] and ref["hidden_requirement_pass_rate"] == 1.0 and not ref["escalated_to_claude"]
    # A broken patch: recorded offline first, then escalated; the final result is Claude's, not the Free Team's.
    Sim(monkeypatch, tmp_path, patch_b="raise SystemExit(1)\n")
    broken = h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    assert broken["free"]["patch_applied"] and not broken["free_visible_pass"] and broken["escalated_to_claude"]


def test_visible_gate_reads_only_the_visible_result():
    assert list(inspect.signature(h.visible_gate).parameters) == ["result"]
    assert h.visible_gate({"visible_pass": True, "hidden_full_pass": False}) is True
    assert h.visible_gate({"visible_pass": False, "hidden_full_pass": True}) is False


def test_provider_failure_is_infra_and_escalates(monkeypatch, tmp_path):
    waits = []
    monkeypatch.setattr(h.time, "sleep", waits.append)
    Sim(monkeypatch, tmp_path, patch_b=None)  # Gemini times out twice
    result = h.run_treatment(_run("TREATMENT"), h.ClaudeBudget(0), CREDS)
    assert result["infra_failure"] and result["provider_failure"].startswith("gemini_free")
    assert result["gemini_free_calls"] == 2 and result["escalated_to_claude"] and waits == [h.PROVIDER_RETRY_WAIT_S]


def test_claude_hard_cap_counts_the_ledger():
    budget = h.ClaudeBudget(11)
    budget.take()
    with pytest.raises(h.HardCapReached):
        budget.take()
    assert h.MAX_CLAUDE_CALLS == 12


def test_claude_reservations_survive_a_restart(tmp_path):
    path = tmp_path / "claude_invocations.jsonl"
    first = h.ClaudeBudget(0, path=path)
    for i in range(12):
        first.take(f"r{i}")  # e.g. the process dies right after invoking Claude, before the ledger line
    restarted = h.ClaudeBudget(0, path=path)  # the ledger says 0, the reservations say 12
    with pytest.raises(h.HardCapReached):
        restarted.take("r13")


def test_scoring_cannot_be_tampered_with_by_the_code_under_test(tmp_path):
    ws = h.fresh_workspace("T6", tmp_path, "ws")
    reference = (TASKS / "T6" / "reference" / "lock.py").read_text(encoding="utf-8")
    # Code that, when imported by the visible suite, tries to rewrite the hidden test to always pass.
    (ws / "lock.py").write_text("import pathlib\n"
                                "pathlib.Path('test_hidden.py').write_text('def test_ok():\\n    pass\\n')\n"
                                + (TASKS / "T6" / "naive" / "lock.py").read_text(encoding="utf-8"),
                                encoding="utf-8")
    result = h.score(ws, "T6")
    assert result["visible_pass"] and not result["hidden_full_pass"]  # the hidden suite stayed pristine
    (ws / "lock.py").write_text(reference, encoding="utf-8")
    assert h.score(ws, "T6")["hidden_full_pass"]


def test_malformed_provider_reply_is_a_handled_failure(monkeypatch):
    monkeypatch.setattr(h, "_post_json", lambda *a, **k: {"choices": []})
    attempts: list = []
    with pytest.raises(h.ProviderFailure):
        h.with_one_retry("groq", lambda: h.call_groq(CREDS, "x"), attempts, sleep=lambda s: None)
    assert [x["ok"] for x in attempts] == [False, False]


def test_campaign_refuses_uncommitted_frozen_files(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        out = " M docs/benchmarks/b3/tasks/T1/goal.md" if argv[1] == "status" else "abc123"
        return type("P", (), {"stdout": out})()
    monkeypatch.setattr(h.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="uncommitted"):
        h.frozen_commit()
    assert calls[0][-len(h.FROZEN_PATHS):] == list(h.FROZEN_PATHS)


def test_a_dirty_tree_aborts_before_any_provider_call(monkeypatch, capsys):
    monkeypatch.setattr(h, "campaign_identity", lambda: (_ for _ in ()).throw(RuntimeError("uncommitted")))
    monkeypatch.setattr(h, "safety_check", lambda creds: pytest.fail("no provider may be called"))
    monkeypatch.setattr(h, "credentials", lambda: pytest.fail("credentials are not even read"))
    assert h.main(["run", h.UNBILLED_FLAG]) == 2 and "not started" in capsys.readouterr().out


def test_scoring_does_not_inherit_host_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "paid-should-not-leak")
    (tmp_path / "test_env.py").write_text("import os\n\ndef test_env():\n"
                                          "    assert 'GEMINI_API_KEY' not in os.environ\n", encoding="utf-8")
    assert h.run_pytest(tmp_path, "test_env.py")["passed"]


@pytest.mark.docker
def test_scoring_runs_in_the_docker_sandbox_without_network(monkeypatch, tmp_path):
    monkeypatch.setattr(h, "SCORING_BACKEND", "docker")
    (tmp_path / "test_net.py").write_text(
        "import socket, pytest\n\ndef test_no_network():\n"
        "    with pytest.raises(OSError):\n        socket.create_connection(('1.1.1.1', 53), timeout=3)\n", encoding="utf-8")
    assert h.run_pytest(tmp_path, "test_net.py")["passed"]
    ws = h.fresh_workspace("T6", tmp_path, "ws")
    (ws / "lock.py").write_text((TASKS / "T6" / "reference" / "lock.py").read_text(encoding="utf-8"), encoding="utf-8")
    assert h.score(ws, "T6")["hidden_full_pass"]


def test_a_restart_under_another_freeze_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(h, "CAMPAIGN_FILE", tmp_path / "campaign.json")
    monkeypatch.setattr(h, "LEDGER_FILE", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(h, "CLAUDE_RESERVATIONS", tmp_path / "claude_invocations.jsonl")
    monkeypatch.setattr(h, "frozen_commit", lambda: "c1")
    monkeypatch.setattr(h, "docker_image_id", lambda: "img1")
    monkeypatch.setattr(h, "frozen_digest", lambda: "d1")
    assert h.campaign_identity()["freeze_commit"] == "c1"   # first start records it
    monkeypatch.setattr(h, "frozen_commit", lambda: "c2")   # a later commit that does not touch frozen files
    assert h.campaign_identity()["freeze_commit"] == "c1"
    monkeypatch.setattr(h, "frozen_digest", lambda: "d2")   # tasks, rules or scorer changed after the start
    with pytest.raises(RuntimeError, match="another freeze"):
        h.campaign_identity()
    (tmp_path / "campaign.json").unlink()
    (tmp_path / "ledger.jsonl").write_text("{}\n")
    with pytest.raises(RuntimeError, match="refusing to guess"):
        h.campaign_identity()


def test_claude_is_invoked_by_explicit_path_and_checked_for_real(monkeypatch):
    assert h.CLAUDE_EXE.name == "claude.exe" and h.CLAUDE_VERSION
    source = (ROOT / "scripts" / "b3_harness.py").read_text(encoding="utf-8")
    assert 'run(["claude"' not in source and "[\"claude\", " not in source  # never a PATH lookup
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return type("P", (), {"stdout": "2.1.140 (Claude Code)", "returncode": 0})()
    monkeypatch.setattr(h.subprocess, "run", fake_run)
    monkeypatch.setattr(h, "run_claude", lambda cwd, goal: pytest.fail("a wrong version is never invoked"))
    assert h.claude_check() is False and calls[0][0] == str(h.CLAUDE_EXE)
    monkeypatch.setattr(h.subprocess, "run", lambda argv, **k: type("P", (), {"stdout": f"{h.CLAUDE_VERSION} (Claude Code)"})())
    monkeypatch.setattr(h, "run_claude", lambda cwd, goal: {"ok": False, "returncode": 1, "models": []})
    assert h.claude_check() is False  # frozen options rejected
    monkeypatch.setattr(h, "run_claude", lambda cwd, goal: {"ok": True, "models": [h.CLAUDE_MODEL]})
    assert h.claude_check() is True


def test_a_failed_claude_invocation_stops_the_campaign(monkeypatch, tmp_path):
    for name in ("LEDGER_FILE", "CAMPAIGN_FILE", "CLAUDE_RESERVATIONS"):
        monkeypatch.setattr(h, name, tmp_path / f"{name}.json")
    monkeypatch.setattr(h, "campaign_identity", lambda: {"freeze_commit": "c"})
    monkeypatch.setattr(h, "credentials", lambda: CREDS)
    monkeypatch.setattr(h, "safety_check", lambda creds: True)
    ran = []

    def failing_control(run, budget, secrets):
        ran.append(run["run_id"])
        return {"run_id": run["run_id"], "visible_pass": False, "hidden_requirement_pass_rate": 0.0,
                "escalated_to_claude": False, "claude": {"ok": False, "returncode": 1}}
    monkeypatch.setattr(h, "run_control", failing_control)
    assert h.main(["run", h.UNBILLED_FLAG]) == 3
    assert ran == ["b3_run_01"] and len(h.read_ledger()) == 1  # recorded, then stopped


def test_campaign_needs_the_unbilled_confirmation(capsys):
    assert h.main(["run"]) == 2 and h.UNBILLED_FLAG in capsys.readouterr().out
    assert h.main([]) == 2


def test_no_route_to_gemini_paid(tmp_path):
    env = tmp_path / ".env"
    env.write_text('GEMINI_API_KEY="paid-key-123456"\nGEMINI_FREE_API_KEY=free-key-654321\nGROQ_API_KEY=g\n')
    creds = h.credentials(h.load_env(env))
    assert creds.gemini_free == "free-key-654321" and "paid-key-123456" not in creds.secrets()
    env.write_text("GEMINI_API_KEY=same-key-000000\nGEMINI_FREE_API_KEY=same-key-000000\n")
    with pytest.raises(RuntimeError, match="Gemini Paid"):
        h.credentials(h.load_env(env))
    env.write_text("GEMINI_API_KEY=paid-key-123456\n")  # no free key: never falls back to the paid one
    assert h.credentials(h.load_env(env)).gemini_free == ""
    source = (ROOT / "scripts" / "b3_harness.py").read_text(encoding="utf-8")
    assert source.count('"GEMINI_API_KEY"') == 1  # only in PAID_GEMINI_VARS, the refusal guard
    assert "key=" not in h.GEMINI_URL and h.GEMINI_FREE_MODEL in h.GEMINI_URL
    assert "x-goog-api-key" in inspect.getsource(h.call_gemini_free)


def test_frozen_models_and_claude_restrictions():
    assert (h.GROQ_MODEL, h.GEMINI_FREE_MODEL, h.CLAUDE_MODEL) == ("qwen/qwen3.8-27b", "gemini-3.8-flash",
                                                                   "claude-opus-5-5")
    assert "--dangerously-skip-permissions" not in h.CLAUDE_ARGS
    assert h.CLAUDE_ARGS[h.CLAUDE_ARGS.index("--permission-prompts") + 1] == "none"
    assert "--allowedTools" not in h.CLAUDE_ARGS and not any("Bash" in arg for arg in h.CLAUDE_ARGS)  # runs nothing


def test_reasoning_and_code_extraction():
    assert h.extract_python_code("<think>```python\nwrong\n```</think>\n```python\nright = 1\n```") == "right = 1\n"
    assert h.extract_python_code("x = 2") == "x = 2\n"
    assert h.extract_python_code("<think>never closed ```python\nx\n```") == "\n"


# ------------------------------------------------------------------ decision rule
def _ledger(free_pass: int, avoided: int, lost: int = 0, infra: int = 0, veto: bool = False):
    runs = []
    for i, task in enumerate(a.TASKS):
        escalated = i >= avoided
        runs.append({"run_id": f"c{i}", "task_id": task, "arm": "CONTROL", "hidden_requirement_pass_rate": 1.0,
                     "visible_pass": True, "security_blocking_findings": 0, "claude_calls": 1,
                     "escalated_to_claude": False, "infra_failure": i < infra})
        runs.append({"run_id": f"t{i}", "task_id": task, "arm": "TREATMENT",
                     "hidden_requirement_pass_rate": 0.0 if i < lost else 1.0, "visible_pass": not (veto and i == 0),
                     "security_blocking_findings": 0, "claude_calls": int(escalated),
                     "escalated_to_claude": escalated, "free_visible_pass": not escalated,
                     "free_hidden_full_pass": i < free_pass, "free_hidden_requirement_pass_rate": 1.0,
                     "infra_failure": False})
    return runs, [{"run_id": r["run_id"]} for r in runs]


@pytest.mark.parametrize("args, verdict", [
    ((5, 5), "STRONG GO"),
    ((4, 4, 1), "STRONG GO"),
    ((3, 3), "GO"),
    ((4, 4, 2), "UNCLEAR"),          # loses 2 tasks
    ((4, 4, 0, 2), "UNCLEAR"),       # reliability 10/12 = 83.3% < 90%
    ((1, 4), "NO-GO"),               # Free Team Full Pass <= 1
    ((4, 1), "NO-GO"),               # Claude avoided <= 1
    ((5, 5, 0, 0, True), "NO-GO"),   # a regression veto
    ((2, 2), "UNCLEAR"),
])
def test_decision_rule(args, verdict):
    runs, schedule = _ledger(*args)
    assert a.analyze(runs, schedule)["verdict"] == verdict


def test_full_pass_requires_no_escalation_and_matrix_must_be_complete():
    runs, schedule = _ledger(4, 2)  # 4 hidden full passes, but only 2 runs were not escalated
    stats = a.analyze(runs, schedule)
    assert stats["free_hidden_full_pass_count"] == 2 and stats["verdict"] == "UNCLEAR"
    assert a.analyze(runs[:-1], schedule)["verdict"] == "INCOMPLETE"
    assert "Gemini Paid calls | 0" in a.generate_report(a.analyze(*_ledger(5, 5)))


def test_schedule_is_the_frozen_matrix():
    schedule = json.loads((ROOT / "docs" / "benchmarks" / "b3" / "SCHEDULE.json").read_text(encoding="utf-8"))
    assert len(schedule) == 12 and {s["seed"] for s in schedule} == {20261007}
    assert sorted((s["task_id"], s["arm"]) for s in schedule) == sorted(
        (t, arm) for t in a.TASKS for arm in ("CONTROL", "TREATMENT"))
