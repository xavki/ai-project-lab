"""Isolated scorer for B2 benchmark runs.

Evaluates production files against original visible tests and hidden acceptance tests.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
B2 = REPO / "docs" / "benchmarks" / "b2"
TASKS = B2 / "tasks"


def run_pytest(target_dir: Path, test_relpath: str | None = None) -> tuple[int, str]:
    import os
    env = dict(os.environ)
    env["PYTHONPATH"] = str(target_dir) + ";" + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider"]
    if test_relpath:
        cmd.append(test_relpath)
    res = subprocess.run(cmd, cwd=target_dir, capture_output=True, text=True, check=False, env=env)
    return res.returncode, res.stdout + "\n" + res.stderr


def score_workspace(task_id: str, workspace_dir: Path) -> dict:
    td = TASKS / task_id
    if not td.is_dir():
        raise FileNotFoundError(f"Task directory missing: {td}")
        
    with tempfile.TemporaryDirectory(prefix=f"b2-score-{task_id}-") as tmp_dir:
        tmp = Path(tmp_dir)
        
        # Copy workspace production files (excluding pytest caches, git, tests)
        for item in workspace_dir.iterdir():
            if item.name in ("tests", ".git", ".pytest_cache", "__pycache__", ".project"):
                continue
            if item.is_file():
                shutil.copy2(item, tmp / item.name)
            elif item.is_dir():
                shutil.copytree(item, tmp / item.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                
        # Copy original visible tests and hidden tests into scoring dir
        shutil.copytree(td / "project" / "tests", tmp / "tests")
        shutil.copytree(td / "hidden", tmp / "hidden")
        
        # Run pytest
        code, out = run_pytest(tmp)
        
        # Parse requirement pass rate
        hidden_files = list((td / "hidden").glob("*.py"))
        total_reqs = len(hidden_files)
        passed_reqs = 0
        
        for hf in hidden_files:
            # Run test file individually to check pass/fail per requirement
            sub_code, _ = run_pytest(tmp, f"hidden/{hf.name}")
            if sub_code == 0:
                passed_reqs += 1
                
        pass_rate = passed_reqs / total_reqs if total_reqs > 0 else 0.0
        
        return {
            "task": task_id,
            "pytest_exit_code": code,
            "total_requirements": total_reqs,
            "passed_requirements": passed_reqs,
            "requirement_pass_rate": pass_rate,
            "raw_output": out[:2000]
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=[f"T{i}" for i in range(1, 7)])
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    
    res = score_workspace(args.task, args.workspace)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
