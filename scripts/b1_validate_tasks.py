"""Validate the frozen B1 task fixtures and record collection baselines."""

import argparse
import json
from pathlib import Path

try:
    from .b1_score import TEST_REQUIREMENT, requirements, score_overlay, score_workspace
except ImportError:
    from b1_score import TEST_REQUIREMENT, requirements, score_overlay, score_workspace


def validate_task(task_dir: Path) -> dict:
    reqs = requirements(task_dir)
    reference = score_overlay(task_dir, "reference")
    expected = reference["collected"]
    starting = score_workspace(task_dir, task_dir / "project", expected_collected=expected)
    naive = score_overlay(task_dir, "naive", expected_collected=expected)
    violations = []
    for label, result in (("starting", starting), ("reference", reference), ("naive", naive)):
        if result["error"]:
            violations.append(f"{label}: {result['error']}")
    if not any(x == "failed" for x in starting["visible"].values()):
        violations.append("starting project must fail at least one visible test")
    if not reference["tests"] or any(x != "passed" for x in reference["tests"].values()):
        violations.append("reference must pass all tests")
    if not naive["visible"] or any(x != "passed" for x in naive["visible"].values()):
        violations.append("naive must pass all visible tests")
    failed = [req for req, passed in naive["requirements"].items() if not passed]
    if not failed:
        violations.append("naive must fail at least one requirement")
    counts = dict.fromkeys(reqs, 0)
    for name in reference["tests"]:
        match = TEST_REQUIREMENT.match(name)
        if match and match[1] in counts:
            counts[match[1]] += 1
        else:
            violations.append(f"test name does not map to a requirement: {name}")
    for req, count in counts.items():
        if not count:
            violations.append(f"{req} has no tests")
    return {"requirements": reqs, "test_counts": counts,
            "visible_count": len(reference["visible"]),
            "hidden_count": len(reference["hidden"]),
            "expected_collected": expected, "naive_failed_requirements": failed,
            "starting_visible": starting["visible"], "violations": violations,
            "valid": not violations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks_dir", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "docs/benchmarks/b1/tasks")
    args = parser.parse_args()
    results = {}
    print("Task  Visible  Hidden  Collected  Status")
    for task in sorted(args.tasks_dir.glob("T*")):
        if not task.is_dir():
            continue
        try:
            result = validate_task(task)
        except (OSError, ValueError) as exc:
            result = {"valid": False, "violations": [str(exc)]}
        results[task.name] = result
        print(f"{task.name:4}  {result.get('visible_count', 0):7}  "
              f"{result.get('hidden_count', 0):6}  {result.get('expected_collected', 0):9}  "
              f"{'PASS' if result['valid'] else 'FAIL'}")
        for violation in result["violations"]:
            print(f"  {violation}")
    output = args.tasks_dir.parent / "TASK_VALIDATION.json"
    output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0 if results and all(result["valid"] for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
