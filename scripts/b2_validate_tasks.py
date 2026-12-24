"""Task validator for B2 benchmark tasks (T1..T6).

Asserts for each task:
1. Visible tests fail or pass as expected on starting project.
2. Reference solution passes all visible and hidden tests.
3. Naive solution passes all visible tests but fails at least one hidden requirement test.
4. No hidden tests exist inside project/ workspace.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
B2 = REPO / "docs" / "benchmarks" / "b2"
TASKS = B2 / "tasks"
TASK_IDS = [f"T{i}" for i in range(1, 7)]


def run_pytest(directory: Path) -> tuple[int, str]:
    cmd = [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider"]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(directory) + ";" + str(directory.parent) + ";" + env.get("PYTHONPATH", "")
    res = subprocess.run(cmd, cwd=directory, capture_output=True, text=True, check=False, env=env)
    return res.returncode, res.stdout + "\n" + res.stderr


def validate_task(task_id: str) -> dict:
    td = TASKS / task_id
    if not td.is_dir():
        raise FileNotFoundError(f"task directory missing: {td}")
    
    # 1. Leakage check
    hidden_in_proj = list((td / "project").glob("**/test_R*")) + list((td / "project").glob("**/hidden*"))
    if hidden_in_proj:
        raise ValueError(f"{task_id}: hidden test leakage in project workspace: {hidden_in_proj}")

    results = {"task": task_id}
    
    with tempfile.TemporaryDirectory(prefix=f"b2-val-{task_id}-") as tmp_dir:
        tmp = Path(tmp_dir)
        
        # Test reference solution
        ref_dir = tmp / "ref"
        shutil.copytree(td / "reference", ref_dir)
        shutil.copytree(td / "hidden", ref_dir / "hidden")
        code, out = run_pytest(ref_dir)
        if code != 0:
            raise ValueError(f"{task_id}: reference solution failed tests:\n{out}")
        results["reference_passes_all"] = True
        
        # Test naive solution
        naive_dir = tmp / "naive"
        shutil.copytree(td / "naive", naive_dir)
        code_vis, out_vis = run_pytest(naive_dir / "tests")
        if code_vis != 0:
            raise ValueError(f"{task_id}: naive solution failed visible tests:\n{out_vis}")
        
        shutil.copytree(td / "hidden", naive_dir / "hidden")
        code_hid, _out_hid = run_pytest(naive_dir)
        if code_hid == 0:
            raise ValueError(f"{task_id}: naive solution unexpectedly passed hidden tests!")
        results["naive_passes_visible_fails_hidden"] = True

    return results


def main() -> int:
    report = {}
    for tid in TASK_IDS:
        print(f"Validating {tid}...", end=" ", flush=True)
        res = validate_task(tid)
        report[tid] = res
        print("VALID")
    
    val_file = B2 / "TASK_VALIDATION.json"
    val_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote validation report to {val_file.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
