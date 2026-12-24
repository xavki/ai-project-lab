"""B3 task validation (Amendment A2).

For each task T1-T6:
1. the INITIAL project (the bug) fails at least one visible test, so the visible gate can reject a non-fix;
2. the REFERENCE solution passes every visible and hidden test;
3. the NAIVE solution (a plausible partial fix) passes every visible test but fails a hidden one, so the hidden
   tests still measure behaviour the visible tests do not fully cover;
4. hidden tests are not part of the project a model receives.

Writes docs/benchmarks/b3/TASK_VALIDATION.json.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS_DIR = ROOT / "docs" / "benchmarks" / "b3" / "tasks"
OUT_FILE = ROOT / "docs" / "benchmarks" / "b3" / "TASK_VALIDATION.json"


def run_pytest(cwd: Path, test_file: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", test_file, "-q", "-p", "no:cacheprovider"],
        cwd=cwd, capture_output=True, text=True, timeout=120, check=False,
    )
    out = proc.stdout + proc.stderr
    counts = {k: int(m.group(1)) if (m := re.search(rf"(\d+) {k}", out)) else 0 for k in ("passed", "failed", "error")}
    return {"pass": proc.returncode == 0, "passed": counts["passed"],
            "total": counts["passed"] + counts["failed"] + counts["error"]}


def _suite(task_dir: Path, overlay: str | None, test_file: str) -> dict:
    """Project (+ solution overlay) with ONE test suite: visible from project/, hidden from hidden/."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        shutil.copytree(task_dir / "project", tmp_path, dirs_exist_ok=True)
        if overlay:
            shutil.copytree(task_dir / overlay, tmp_path, dirs_exist_ok=True)
        if test_file == "test_hidden.py":
            shutil.copy2(task_dir / "hidden" / test_file, tmp_path / test_file)
        return run_pytest(tmp_path, test_file)


def validate_task(task_dir: Path) -> dict:
    result: dict = {"task_id": task_dir.name}
    for label, overlay in (("initial", None), ("reference", "reference"), ("naive", "naive")):
        for suite in ("visible", "hidden"):
            result[f"{label}_{suite}"] = _suite(task_dir, overlay, f"test_{suite}.py")
    result["hidden_isolated"] = not (task_dir / "project" / "test_hidden.py").exists()
    result["valid"] = bool(
        not result["initial_visible"]["pass"]
        and result["reference_visible"]["pass"] and result["reference_hidden"]["pass"]
        and result["naive_visible"]["pass"] and not result["naive_hidden"]["pass"]
        and result["hidden_isolated"]
    )
    print(f"Task {result['task_id']}: {'VALID' if result['valid'] else 'INVALID'}")
    for label in ("initial", "reference", "naive"):
        v, h = result[f"{label}_visible"], result[f"{label}_hidden"]
        print(f"  {label:<9} visible {v['passed']}/{v['total']} {'PASS' if v['pass'] else 'FAIL'}"
              f" | hidden {h['passed']}/{h['total']} {'PASS' if h['pass'] else 'FAIL'}")
    return result


def main() -> int:
    print("--- Validating B3 tasks (T1-T6, Amendment A2) ---")
    results = [validate_task(d) for d in sorted(TASKS_DIR.glob("T*")) if d.is_dir()]
    OUT_FILE.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    all_valid = all(r["valid"] for r in results)
    print(f"\nSaved {OUT_FILE}\nALL TASKS VALID: {all_valid}")
    return 0 if all_valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
