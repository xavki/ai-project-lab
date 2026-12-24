"""Regression gate: tests must pass and lint/typecheck debt must not grow.

    .venv\\Scripts\\python scripts\\check.py      (Windows)
    .venv/bin/python scripts/check.py           (Linux/macOS)

Exit codes:
    0  PASS             tests pass and ruff/mypy counts are <= the baseline in docs/AUDIT.md
    1  FAIL             tests failing, or lint/typecheck debt grew
    2  SETUP INCOMPLETE a required tool (pytest, ruff, mypy) is not installed in THIS interpreter;
                        nothing was judged. Prepare the dev environment (see CONTRIBUTING.md) and run again.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = {"ruff": 69, "mypy": 60}
TOOLS = ("pytest", "ruff", "mypy")
SETUP_HINT = ("python -m venv .venv && .venv\\Scripts\\python -m pip install -e \".[dev]\"  "
              "(Linux/macOS: .venv/bin/python)")


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, "-m", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def count(pattern: str, text: str) -> int | None:
    match = re.search(pattern, text)
    return int(match.group(1)) if match else None


def main() -> int:
    print(f"python: {sys.executable}")
    missing = [tool for tool in TOOLS if importlib.util.find_spec(tool) is None]
    if missing:
        print(f"NOT INSTALLED in this interpreter: {', '.join(missing)}")
        print(f"Prepare the development environment:\n    {SETUP_HINT}")
        print("REGRESSION GATE: SETUP INCOMPLETE (nothing was judged; this is not a test failure)")
        return 2

    code, out = run(["pytest", "tests", "-q", "-p", "no:cacheprovider"])
    summary = next((line for line in reversed(out.splitlines()) if "passed" in line or "error" in line
                    or "failed" in line), "?").strip()
    tests_ok = code == 0
    print(f"pytest: {'OK' if tests_ok else 'TESTS FAILING'} - {summary}")

    _, ruff_out = run(["ruff", "check", "ai_lab", "tests", "scripts"])
    ruff = 0 if "All checks passed" in ruff_out else count(r"Found (\d+) error", ruff_out)
    _, mypy_out = run(["mypy", "ai_lab", "--ignore-missing-imports"])
    mypy = 0 if "Success: no issues found" in mypy_out else count(r"Found (\d+) error", mypy_out)

    debt_ok = True
    for name, value in (("ruff", ruff), ("mypy", mypy)):
        if value is None:  # the tool ran but its output was not understood: never count that as 0
            debt_ok = False
            print(f"{name}: UNREADABLE OUTPUT (not counted as a pass)")
            continue
        grew = value > BASELINE[name]
        debt_ok = debt_ok and not grew
        print(f"{name}: {value} (baseline {BASELINE[name]}){'  <-- GREW' if grew else ''}")

    ok = tests_ok and debt_ok
    reason = "" if ok else " (" + ", ".join(r for r, bad in (("tests failing", not tests_ok),
                                                             ("lint/typecheck debt", not debt_ok)) if bad) + ")"
    print(f"REGRESSION GATE: {'PASS' if ok else 'FAIL'}{reason}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
