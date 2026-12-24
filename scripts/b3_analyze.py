"""B3 analysis: applies the frozen decision rule of docs/benchmarks/b3/PROTOCOL.md section 6 to ledger.jsonl and
writes REPORT.md.

Operational definitions (frozen with the protocol, before any run):
- Free Team Full Pass (per task): the Free Team artifact passes every hidden test AND the run was not escalated.
- Claude avoided (per task): the TREATMENT run did not invoke Claude CLI.
- Task lost: the final TREATMENT hidden test pass rate is lower than CONTROL's on the same task.
- Infrastructure reliability: share of the 12 runs without an infrastructure failure (a provider failing twice,
  a Claude CLI error or timeout).
- Vetoes (per task, relative to CONTROL): security = the final TREATMENT artifact has more blocking static
  security findings than CONTROL's; regression = CONTROL's final artifact passes the visible tests and the final
  TREATMENT artifact does not.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = ROOT / "docs" / "benchmarks" / "b3"
LEDGER_FILE = BENCH_DIR / "ledger.jsonl"
SCHEDULE_FILE = BENCH_DIR / "SCHEDULE.json"
REPORT_FILE = BENCH_DIR / "REPORT.md"
TASKS = ("T1", "T2", "T3", "T4", "T5", "T6")


def load_ledger(path: Path = LEDGER_FILE) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def decide(free_full_pass: int, avoided: int, tasks_lost: int, reliability: float, vetoes: int) -> str:
    """Section 6 of PROTOCOL.md, in its order: NO-GO conditions first."""
    if free_full_pass <= 1 or avoided <= 1 or vetoes >= 1:
        return "NO-GO"
    if tasks_lost <= 1 and free_full_pass >= 4 and avoided >= 4 and reliability >= 90.0:
        return "STRONG GO"
    if tasks_lost <= 1 and free_full_pass >= 3 and avoided >= 3 and reliability >= 90.0:
        return "GO"
    return "UNCLEAR"


def analyze(runs: list[dict[str, Any]] | None = None, schedule: list[dict] | None = None) -> dict[str, Any]:
    runs = load_ledger() if runs is None else runs
    schedule = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8")) if schedule is None else schedule
    by_id = {r["run_id"]: r for r in runs}
    missing = [s["run_id"] for s in schedule if s["run_id"] not in by_id]
    if missing or len(by_id) != len(schedule):
        return {"verdict": "INCOMPLETE", "error": f"ledger does not hold the {len(schedule)} scheduled runs "
                                                  f"(missing: {', '.join(missing) or 'none'})"}
    pair = {(r["task_id"], r["arm"]): r for r in by_id.values()}
    per_task = []
    for task in TASKS:
        c, t = pair[(task, "CONTROL")], pair[(task, "TREATMENT")]
        security_veto = t["security_blocking_findings"] > c["security_blocking_findings"]
        regression_veto = bool(c["visible_pass"]) and not t["visible_pass"]
        per_task.append({
            "task_id": task, "control_quality": c["hidden_requirement_pass_rate"],
            "treatment_quality": t["hidden_requirement_pass_rate"],
            "lost": t["hidden_requirement_pass_rate"] < c["hidden_requirement_pass_rate"],
            "free_visible_pass": bool(t.get("free_visible_pass")),
            "free_hidden_rate": float(t.get("free_hidden_requirement_pass_rate") or 0.0),
            "free_full_pass": bool(t.get("free_hidden_full_pass")) and not t["escalated_to_claude"],
            "escalated": bool(t["escalated_to_claude"]), "avoided": int(t["claude_calls"]) == 0,
            "claude_calls": (int(c["claude_calls"]), int(t["claude_calls"])),
            "security_veto": security_veto, "regression_veto": regression_veto,
        })
    all_runs = list(by_id.values())
    infra_failures = sum(bool(r.get("infra_failure")) for r in all_runs)
    reliability = 100.0 * (len(all_runs) - infra_failures) / len(all_runs)
    treatment = [pair[(task, "TREATMENT")] for task in TASKS]
    stats = {
        "control_quality": sum(p["control_quality"] for p in per_task) / len(TASKS),
        "final_treatment_quality": sum(p["treatment_quality"] for p in per_task) / len(TASKS),
        "tasks_lost": sum(p["lost"] for p in per_task),
        "free_visible_pass_count": sum(p["free_visible_pass"] for p in per_task),
        "free_hidden_full_pass_count": sum(p["free_full_pass"] for p in per_task),
        "free_hidden_req_rate_mean": sum(p["free_hidden_rate"] for p in per_task) / len(TASKS),
        "claude_calls_avoided_count": sum(p["avoided"] for p in per_task),
        "control_claude_calls": sum(p["claude_calls"][0] for p in per_task),
        "treatment_claude_calls": sum(p["claude_calls"][1] for p in per_task),
        "groq_calls": sum(int(r.get("groq_calls", 0)) for r in treatment),
        "groq_tokens": sum(int(r.get("groq_input_tokens", 0)) + int(r.get("groq_output_tokens", 0))
                           for r in treatment),
        "gemini_free_calls": sum(int(r.get("gemini_free_calls", 0)) for r in treatment),
        "gemini_free_tokens": sum(int(r.get("gemini_free_input_tokens", 0)) + int(r.get("gemini_free_output_tokens", 0))
                                  for r in treatment),
        "gemini_paid_calls": 0,
        "infra_failures": infra_failures, "reliability": reliability,
        "vetoes": sum(p["security_veto"] + p["regression_veto"] for p in per_task),
        "total_time_s": sum(float(r.get("elapsed_seconds", 0)) for r in all_runs),
        "per_task": per_task,
    }
    stats["verdict"] = decide(stats["free_hidden_full_pass_count"], stats["claude_calls_avoided_count"],
                              stats["tasks_lost"], reliability, stats["vetoes"])
    return stats


def generate_report(stats: dict[str, Any]) -> str:
    def pct(x: float) -> str:
        return f"{x * 100:.1f}%"
    lines = [
        "# B3 report: Free-Cloud-First (Groq + Gemini Free) + Claude CLI fallback", "",
        (f"Decision: **{stats['verdict']}** (N=6 paired tasks: exploratory engineering evidence, not strong "
         "statistical inference)."), "",
        "Models: Groq `qwen/qwen3.8-27b` (Amendment A1), Gemini Free `gemini-3.8-flash`, Claude CLI `claude-opus-5-5`.",
        "",
        "| Metric | Value |", "|---|---|",
        f"| CONTROL quality (hidden test pass rate) | {pct(stats['control_quality'])} |",
        f"| Final TREATMENT quality | {pct(stats['final_treatment_quality'])} |",
        f"| Tasks lost vs CONTROL | {stats['tasks_lost']} / 6 |",
        f"| Free Team Full Pass (no escalation) | {stats['free_hidden_full_pass_count']} / 6 |",
        f"| Free Team visible gate pass | {stats['free_visible_pass_count']} / 6 |",
        f"| Free Team mean hidden pass rate | {pct(stats['free_hidden_req_rate_mean'])} |",
        f"| Claude avoided | {stats['claude_calls_avoided_count']} / 6 |",
        f"| Claude CLI calls (CONTROL / TREATMENT) | {stats['control_claude_calls']} / {stats['treatment_claude_calls']} |",
        f"| Groq calls / tokens | {stats['groq_calls']} / {stats['groq_tokens']} |",
        f"| Gemini Free calls / tokens | {stats['gemini_free_calls']} / {stats['gemini_free_tokens']} |",
        f"| Gemini Paid calls | {stats['gemini_paid_calls']} |",
        f"| Infrastructure reliability | {stats['reliability']:.1f}% ({stats['infra_failures']} failures) |",
        f"| Security/regression vetoes | {stats['vetoes']} |", "",
        "| Task | CONTROL | Free visible | Free hidden | Final TREATMENT | Escalated | Claude C/T | Vetoes |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in stats["per_task"]:
        vetoes = ", ".join(v for v, on in (("security", p["security_veto"]), ("regression", p["regression_veto"])) if on)
        lines.append(f"| {p['task_id']} | {pct(p['control_quality'])} | {'PASS' if p['free_visible_pass'] else 'FAIL'} | "
                     f"{pct(p['free_hidden_rate'])} | {pct(p['treatment_quality'])} | {'yes' if p['escalated'] else 'no'} | "
                     f"{p['claude_calls'][0]} / {p['claude_calls'][1]} | {vetoes or '-'} |")
    consequence = {"STRONG GO": "Free-Team + Claude fallback is the project's final architecture.",
                   "GO": "Free-Team + Claude fallback is the project's final architecture.",
                   "NO-GO": "Claude Direct / Premium Simple remains the project's final architecture.",
                   "UNCLEAR": "Results are documented and research is closed; no further benchmark."}
    lines += ["", f"Consequence (PROTOCOL.md section 7): {consequence[stats['verdict']]}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    stats = analyze()
    if stats["verdict"] == "INCOMPLETE":
        print(f"Analysis incomplete: {stats['error']}")
        return 1
    REPORT_FILE.write_text(generate_report(stats), encoding="utf-8")
    print(f"--- B3 decision: {stats['verdict']} --- report: {REPORT_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
