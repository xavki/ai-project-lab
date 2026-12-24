"""Synthetic contract checks for the B1 scoring harness."""

import importlib.util
import random
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scoring = _load("b1_score")
validation = _load("b1_validate_tasks")
analysis = _load("b1_analyze")


@pytest.fixture
def task(tmp_path):
    task = tmp_path / "Tsynthetic"
    for folder in ("project/tests", "hidden", "reference", "naive"):
        (task / folder).mkdir(parents=True)
    (task / "project/SPEC.md").write_text("- R1. Values\n- R2. Edge cases\n")
    (task / "project/widget.py").write_text("def value(x):\n    return 0\n")
    (task / "reference/widget.py").write_text("def value(x):\n    return x\n")
    (task / "naive/widget.py").write_text("def value(x):\n    return max(x, 0)\n")
    (task / "project/tests/test_visible.py").write_text(
        "import pytest\nfrom widget import value\n"
        "@pytest.mark.parametrize('x', [0, 1], ids=['zero', 'one'])\n"
        "def test_R1_values(x):\n    assert value(x) == x\n")
    (task / "hidden/test_hidden.py").write_text(
        "from widget import value\ndef test_R2_negative():\n    assert value(-1) == -1\n")
    return task


def test_aggregation_and_validation(task):
    result = scoring.score_workspace(task, task / "project")
    assert result["error"] is None
    assert result["collected"] == scoring.expected_counts(task) == 3
    assert result["requirements"] == {"R1": False, "R2": False}
    assert result["visible"]["test_R1_values[zero]"] == "passed"
    naive = scoring.score_overlay(task, "naive")
    assert naive["requirements"] == {"R1": True, "R2": False}
    assert naive["requirement_pass_rate"] == .5
    assert validation.validate_task(task)["valid"]


def test_production_filter_and_immutable_tests(task, tmp_path, monkeypatch):
    workspace = tmp_path / "final"
    shutil.copytree(task / "project", workspace)
    (workspace / "tests/test_visible.py").write_text("def test_R1_fake():\n    pass\n")
    (workspace / "conftest.py").write_text("raise RuntimeError('workspace hook loaded')\n")
    for folder in ("nested", "tests", ".project", "graphify-out", ".git",
                   "__pycache__", ".pytest_cache"):
        (workspace / folder).mkdir(exist_ok=True)
        (workspace / folder / "conftest.py").write_text("raise RuntimeError('bad hook')\n")
    for name in ("test_attack.py", "attack_test.py"):
        (workspace / "nested" / name).write_text("raise RuntimeError('bad test')\n")
    for name in ("pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", ".graphifyignore"):
        (workspace / name).write_text("invalid configuration [[[\n")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--invalid-option")
    monkeypatch.setenv("PYTHONPATH", str(workspace))
    result = scoring.score_workspace(task, workspace)
    assert result["error"] is None
    assert result["collected"] == 3
    assert result["requirement_pass_rate"] == 0
    assert "test_R1_fake" not in result["tests"]


def test_collection_mismatch(task):
    result = scoring.score_workspace(task, task / "project", expected_collected=4)
    assert result["error"] == "collection count mismatch: 3 != 4"
    assert len(result["tests"]) == 3
    assert not any(result["requirements"].values())


def test_timeout(task, tmp_path):
    workspace = tmp_path / "slow"
    workspace.mkdir()
    (workspace / "widget.py").write_text("import time\ntime.sleep(30)\ndef value(x): return x\n")
    result = scoring.score_workspace(task, workspace, timeout=1, expected_collected=3)
    assert result["error"] == "timeout after 1 seconds"
    assert result["requirement_pass_rate"] == 0


def test_collection_error(task, tmp_path):
    result = scoring.score_workspace(task, tmp_path / "absent", expected_collected=3)
    assert "collection" in result["error"]
    assert not any(result["requirements"].values())


def test_missing_requirement_and_bad_name(task):
    (task / "project/SPEC.md").write_text("- R1. Values\n- R2. Edges\n- R3. Missing\n")
    result = scoring.score_overlay(task, "reference")
    assert "requirements without tests: R3" in result["error"]
    (task / "hidden/test_hidden.py").write_text("def test_R99_unknown(): pass\n")
    assert not validation.validate_task(task)["valid"]


def test_regressions(task, tmp_path):
    workspace = tmp_path / "broken"
    workspace.mkdir()
    (workspace / "widget.py").write_text("def value(x): return 99\n")
    result = scoring.score_workspace(task, workspace)
    assert scoring.regressions(task, result) == ["test_R1_values[zero]"]


def _scores(delta):
    return [{"task": f"T{i}", "arm": arm, "rep": rep,
             "requirement_pass_rate": .4 + (delta if arm == "treatment" else 0),
             "valid": True, "regressions": 0, "blocking_findings": 0}
            for i in range(3) for arm in ("control", "treatment") for rep in range(3)]


@pytest.mark.parametrize("delta,decision", [(.2, "GO"), (0, "NO-GO"), (.1, "UNCLEAR")])
def test_decision(delta, decision):
    # The boundary example uses heterogeneous deltas so its upper bound reaches the margin.
    scores = _scores(delta)
    if decision == "UNCLEAR":
        for score in scores:
            if score["arm"] == "treatment":
                score["requirement_pass_rate"] = {"T0": .2, "T1": .5, "T2": .8}[score["task"]]
    assert analysis.analyze(scores)["decision"] == decision


@pytest.mark.parametrize("key", ["regressions", "blocking_findings"])
def test_veto(key):
    scores = _scores(.2)
    scores[3][key] = 1
    result = analysis.analyze(scores)
    assert result["decision"] == "UNCLEAR"
    assert result["vetoes"] == [f"treatment has more {key}"]
    scores = _scores(0)
    scores[3][key] = 1
    assert analysis.analyze(scores)["decision"] == "NO-GO"


def test_incomplete_and_invalid_reps():
    scores = _scores(.2)
    for score in scores:
        if score["task"] == "T0" and score["arm"] == "treatment":
            score["valid"] = False
    result = analysis.analyze(scores)
    assert not result["complete"]
    assert result["decision"] == "UNCLEAR"
    assert result["per_task"]["T0"]["delta"] is None
    assert analysis.analyze([])["decision"] == "UNCLEAR"


def test_bootstrap_seed():
    scores = _scores(.2)
    scores[3]["requirement_pass_rate"] = .9
    assert analysis.analyze(scores, resamples=101) == analysis.analyze(scores, resamples=101)
    result = analysis.analyze(scores, seed=42, resamples=19)
    deltas = [task["delta"] for task in result["per_task"].values()]
    rng = random.Random(42)
    boot = sorted(sum(rng.choices(deltas, k=3)) / 3 for _ in range(19))
    expected = [boot[0] + .9 * (boot[1] - boot[0]),
                boot[17] + .1 * (boot[18] - boot[17])]
    assert result["interval"] == pytest.approx(expected)


def test_real_t1_smoke():
    result = validation.validate_task(ROOT / "docs/benchmarks/b1/tasks/T1")
    assert result["valid"], result["violations"]
