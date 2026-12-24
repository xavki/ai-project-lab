"""Isolated, requirement-weighted scoring for benchmark B1."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

EXCLUDED = {
    "tests", "conftest.py", "pytest.ini", "tox.ini", "setup.cfg",
    "pyproject.toml", ".project", "graphify-out", ".git", "__pycache__",
    ".pytest_cache", ".graphifyignore",
}
TEST_REQUIREMENT = re.compile(r"^test_(R\d+)_")


def requirements(task_dir: Path) -> list[str]:
    """Read requirement identifiers from the immutable task spec."""
    return re.findall(r"^- (R\d+)\.",
                      (task_dir / "project" / "SPEC.md").read_text(encoding="utf-8"),
                      re.MULTILINE)


def _ignore(directory, names):
    return [name for name in names if name in EXCLUDED or
            (name.endswith(".py") and (name.startswith("test_") or
                                      name.endswith("_test.py")))]


def _temporary():
    try:
        return tempfile.TemporaryDirectory(prefix="b1-")
    except PermissionError:
        state = Path(__file__).resolve().parents[1] / "state"
        state.mkdir(exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="b1-", dir=state)


def _score(task_dir, final_dir, timeout, python, expected):
    reqs = requirements(task_dir)
    result = {"task": task_dir.name, "tests": {}, "collected": 0,
              "requirements": dict.fromkeys(reqs, False),
              "requirement_pass_rate": 0.0, "visible": {}, "hidden": {},
              "error": None}
    with _temporary() as tmp:
        root = Path(tmp)
        scoring = root / "scoring"
        scoring.mkdir()
        if final_dir.is_dir():
            shutil.copytree(final_dir, scoring, ignore=_ignore, dirs_exist_ok=True)
        shutil.copytree(task_dir / "project" / "tests", scoring / "tests")
        shutil.copy2(task_dir / "hidden" / "test_hidden.py",
                     scoring / "tests" / "test_hidden.py")
        env = {k: v for k, v in os.environ.items()
               if k.upper() not in {"PYTEST_ADDOPTS", "PYTHONPATH"}}
        xml = root / "junit.xml"
        try:
            proc = subprocess.run(
                [python, "-m", "pytest", "tests", "-p", "no:cacheprovider",
                 "-q", f"--junitxml={xml}"], cwd=scoring, env=env,
                timeout=timeout, capture_output=True, text=True, check=False)
        except subprocess.TimeoutExpired:
            result["error"] = f"timeout after {timeout} seconds"
        except OSError as exc:
            result["error"] = f"pytest execution error: {exc}"
        else:
            if proc.returncode not in (0, 1):
                result["error"] = f"pytest collection/execution error (exit {proc.returncode})"
        if xml.exists():
            try:
                cases = list(ET.parse(xml).getroot().iter("testcase"))
                result["collected"] = len(cases)
                for case in cases:
                    name = case.get("name", "")
                    outcome = next((status for tag, status in
                                    (("error", "error"), ("failure", "failed"),
                                     ("skipped", "skipped"))
                                    if case.find(tag) is not None), "passed")
                    if name in result["tests"]:
                        result["error"] = f"duplicate test case name: {name}"
                    result["tests"][name] = outcome
                    hidden = "test_hidden" in case.get("classname", "").split(".")
                    result["hidden" if hidden else "visible"][name] = outcome
            except ET.ParseError as exc:
                result["error"] = f"invalid junit XML: {exc}"
        elif result["error"] is None:
            result["error"] = "pytest produced no junit XML"
        if expected is not None and result["collected"] != expected and result["error"] is None:
            result["error"] = f"collection count mismatch: {result['collected']} != {expected}"
        grouped = {req: [] for req in reqs}
        for name, outcome in result["tests"].items():
            match = TEST_REQUIREMENT.match(name)
            if not match or match[1] not in grouped:
                result["error"] = result["error"] or f"unmapped test: {name}"
            else:
                grouped[match[1]].append(outcome)
        missing = [req for req, outcomes in grouped.items() if not outcomes]
        if missing:
            result["error"] = result["error"] or f"requirements without tests: {', '.join(missing)}"
        if not reqs:
            result["error"] = result["error"] or "SPEC.md contains no requirements"
        if result["error"] is None:
            result["requirements"] = {req: all(x == "passed" for x in outcomes)
                                      for req, outcomes in grouped.items()}
            result["requirement_pass_rate"] = sum(result["requirements"].values()) / len(reqs)
    return result


def score_overlay(task_dir: Path, overlay: str, *, timeout=180, python=sys.executable,
                  expected_collected=None) -> dict:
    """Score a task overlay without changing the original task."""
    with _temporary() as tmp:
        workspace = Path(tmp) / "project"
        shutil.copytree(task_dir / "project", workspace)
        shutil.copytree(task_dir / overlay, workspace, dirs_exist_ok=True)
        return _score(task_dir, workspace, timeout, python, expected_collected)


def expected_counts(task_dir: Path) -> int:
    reference = score_overlay(Path(task_dir), "reference")
    if reference["error"]:
        raise ValueError(f"reference scoring failed: {reference['error']}")
    return reference["collected"]


def score_workspace(task_dir: Path, final_dir: Path, *, timeout: int = 180,
                    python: str = sys.executable, expected_collected=None) -> dict:
    task_dir = Path(task_dir)
    if expected_collected is None:
        reference = score_overlay(task_dir, "reference", timeout=timeout, python=python)
        if reference["error"]:
            result = _score(task_dir, Path(final_dir), timeout, python, None)
            result["error"] = f"reference scoring failed: {reference['error']}"
            result["requirements"] = dict.fromkeys(requirements(task_dir), False)
            result["requirement_pass_rate"] = 0.0
            return result
        expected_collected = reference["collected"]
    return _score(task_dir, Path(final_dir), timeout, python, expected_collected)


def regressions(task_dir: Path, result: dict) -> list[str]:
    starting = score_workspace(task_dir, task_dir / "project")
    return [name for name, outcome in starting["visible"].items()
            if outcome == "passed" and result["visible"].get(name) in {"failed", "error"}]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("final_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(score_workspace(args.task_dir, args.final_dir), indent=2))


if __name__ == "__main__":
    main()
