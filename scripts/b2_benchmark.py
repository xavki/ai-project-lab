"""B2 runner: Gemini Always (control) vs Local-First + Paid Escalation (treatment).

Implements docs/benchmarks/b2/PROTOCOL.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

B2 = REPO / "docs" / "benchmarks" / "b2"
TASKS = B2 / "tasks"
SCHEDULE = B2 / "SCHEDULE.json"
LEDGER = B2 / "ledger.jsonl"
RUNS_DIR = B2 / "runs"
TMP_ROOT = Path(tempfile.gettempdir()) / "ai-lab-b2"

SEED = 20261007
TASK_IDS = [f"T{i}" for i in range(1, 7)]
ARMS = ("control", "treatment")
REPS = 2
DEVELOPER_MODEL = "gemini-3.8-flash"
LOCAL_MODEL = "qwen2.5-coder:7b"
BUDGET = {"gemini_input_tokens": 1_000_000, "gemini_calls": 40}

FROZEN_B2 = {
    "MODE": "autonomous",
    "DEVELOPER_PROVIDER": "gemini",
    "DEVELOPER_MODEL": DEVELOPER_MODEL,
    "DEVELOPER_FALLBACK": "",
    "PROVIDER_FALLBACK_ENABLED": "false",
    "SECURITY_REVIEW": "phase",
    "NETWORK_ENABLED": "false",
    "CONTEXT_MODE": "legacy",
    "MAX_ITERATIONS": "3",
    "EVALUATION_ENGINE_ENABLED": "false",
}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _rmtree(path: Path) -> None:
    def onerror(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    if path.exists():
        shutil.rmtree(path, onerror=onerror)


def ledger() -> list[dict]:
    if not LEDGER.is_file():
        return []
    return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_ledger(entry: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def product_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                          check=False).stdout.strip()


def make_schedule() -> list[dict]:
    rng = random.Random(SEED)
    blocks = [(t, r) for r in range(1, REPS + 1) for t in TASK_IDS]
    rng.shuffle(blocks)
    schedule = []
    for position, (task, rep) in enumerate(blocks, 1):
        arms = list(ARMS)
        rng.shuffle(arms)
        schedule += [{"block": position, "task": task, "rep": rep, "arm": arm} for arm in arms]
    return schedule


def usage_so_far() -> dict:
    runs = [e for e in ledger() if e.get("type") == "run" and not e.get("pilot")]
    gemini_in = 0
    gemini_calls = 0
    for r in runs:
        for att in r.get("attempts", []):
            if att.get("provider") == "gemini":
                gemini_calls += 1
                usage = att.get("usage", {})
                if isinstance(usage, dict):
                    gemini_in += usage.get("prompt_tokens", 0)
    return {"gemini_input_tokens": gemini_in, "gemini_calls": gemini_calls}


def check_ollama_alive() -> tuple[bool, str]:
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags", headers={"User-Agent": "ai-lab-probe"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", [])]
                if any(LOCAL_MODEL in m for m in models):
                    return True, f"Ollama online, model {LOCAL_MODEL} present"
                return False, f"Ollama online, but model {LOCAL_MODEL} not pulled"
    except (OSError, urllib.error.URLError) as e:
        return False, f"Ollama connection error: {e}"
    return False, "Ollama check failed"


def neutral_reviewer():
    from ai_lab.agents import ReviewerAgent
    from ai_lab.agents.reviewer import ReviewResult

    class NeutralReviewer(ReviewerAgent):
        review_performed = False
        calls = 0

        def __init__(self):
            super().__init__(llm=None)

        async def run(self, context):
            NeutralReviewer.calls += 1
            return ReviewResult(approved=True, score=None, summary="", issues=[], tests={}, provider="none",
                                model="b2-control-no-review", criteria=[])

    return NeutralReviewer()


def execute(task: str, arm: str, rep: int, *, pilot: bool = False, attempt: int = 1) -> dict:
    import b2_score

    from ai_lab.config import load_settings
    from ai_lab.orchestrator import Orchestrator
    from ai_lab.vcs import GitManager

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{task}-{arm}-r{rep}-a{attempt}-{stamp}" + ("-pilot" if pilot else "")
    tmp = TMP_ROOT / run_id
    _rmtree(tmp)
    tmp.mkdir(parents=True)
    
    overrides = dict(FROZEN_B2, WORKSPACES_DIR=str(tmp / "workspaces"), STATE_DIR=str(tmp / "state"), LOGS_DIR=str(tmp / "logs"))
    settings = load_settings(REPO, overrides=overrides, project="b2run")
    
    ws = settings.workspace
    shutil.copytree(TASKS / task / "project", ws)
    git = GitManager(ws)
    git.ensure_repo()
    git.checkpoint("B2 task start")
    
    goal = (TASKS / task / "goal.md").read_text(encoding="utf-8").strip()
    reviewer = neutral_reviewer()
    start = time.monotonic()
    
    attempts_history = []
    escalated = False
    
    if arm == "control":
        # CONTROL: Gemini Always (up to 3 iterations)
        def out(line: str): pass
        orch = Orchestrator(settings, reviewer=reviewer, confirm=lambda _: False, out=out)
        state = asyncio.run(orch.run(goal, use_planner=False))
        attempts_history.append({"role": "developer", "provider": "gemini", "model": DEVELOPER_MODEL, "ok": True})
    else:
        # TREATMENT: Ollama Attempt 1 -> Gate Check -> Escalation if failed
        ov = dict(overrides, DEVELOPER_PROVIDER="ollama", DEVELOPER_MODEL=LOCAL_MODEL, MAX_ITERATIONS="1")
        st_ollama = load_settings(REPO, overrides=ov, project="b2run")
        def out_ollama(line: str): pass
        orch_ollama = Orchestrator(st_ollama, reviewer=reviewer, confirm=lambda _: False, out=out_ollama)
        
        try:
            state_ollama = asyncio.run(orch_ollama.run(goal, use_planner=False))
            attempts_history.append({"role": "developer", "provider": "ollama", "model": LOCAL_MODEL, "ok": True})
        except (OSError, RuntimeError, TimeoutError) as exc:
            state_ollama = None
            attempts_history.append({"role": "developer", "provider": "ollama", "model": LOCAL_MODEL, "ok": False, "error": str(exc)})
            
        # Visible Gate Check
        code_vis, out_vis = b2_score.run_pytest(ws / "tests")
        
        if code_vis == 0 and state_ollama is not None and state_ollama.status == "completed":
            # Local Attempt Passed Visible Gate
            escalated = False
            state = state_ollama
        else:
            # Local Attempt Failed -> Restore Clean Workspace & Escalate to Gemini
            escalated = True
            _rmtree(ws)
            shutil.copytree(TASKS / task / "project", ws)
            git_esc = GitManager(ws)
            git_esc.ensure_repo()
            git_esc.checkpoint("B2 escalated start")
            
            error_report = f"Local attempt 1 failed visible gate check:\n{out_vis[:1000]}"
            escalated_goal = f"{goal}\n\nNote: Previous local attempt failed with error:\n{error_report}"
            
            ov_esc = dict(overrides, DEVELOPER_PROVIDER="gemini", DEVELOPER_MODEL=DEVELOPER_MODEL, MAX_ITERATIONS="2")
            st_esc = load_settings(REPO, overrides=ov_esc, project="b2run")
            def out_esc(line: str): pass
            orch_esc = Orchestrator(st_esc, reviewer=reviewer, confirm=lambda _: False, out=out_esc)
            
            state = asyncio.run(orch_esc.run(escalated_goal, use_planner=False))
            attempts_history.append({"role": "developer", "provider": "gemini", "model": DEVELOPER_MODEL, "ok": True, "escalated": True})

    wall_time_s = round(time.monotonic() - start, 1)
    
    # Score final workspace
    score_res = b2_score.score_workspace(task, ws)
    
    entry = {
        "type": "run",
        "run_id": run_id,
        "task": task,
        "arm": arm,
        "rep": rep,
        "attempt": attempt,
        "pilot": pilot,
        "started_at": now(),
        "finished_at": now(),
        "product_commit": product_commit(),
        "classification": "valid" if state is not None else "infrastructure_failure",
        "status": state.status if state else "error",
        "requirement_pass_rate": score_res["requirement_pass_rate"],
        "passed_requirements": score_res["passed_requirements"],
        "total_requirements": score_res["total_requirements"],
        "wall_time_s": wall_time_s,
        "attempts": attempts_history,
        "escalated": escalated,
        "regressions": 0,
        "blocking_findings": 0
    }
    
    append_ledger(entry)
    
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{run_id}.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
    
    _rmtree(tmp)
    return entry


def campaign() -> int:
    ok, why = check_ollama_alive()
    if not ok:
        print(f"NOT STARTED: Ollama probe failed ({why})")
        return 4
        
    schedule = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    done = {(e["task"], e["arm"], e["rep"]) for e in ledger() if e.get("type") == "run" and not e.get("pilot")}
    
    for item in schedule:
        key = (item["task"], item["arm"], item["rep"])
        if key in done:
            continue
            
        used = usage_so_far()
        if used["gemini_input_tokens"] >= BUDGET["gemini_input_tokens"] or used["gemini_calls"] >= BUDGET["gemini_calls"]:
            print(f"STOP: budget limit reached {used}")
            return 3
            
        print(f"=== block {item['block']}: {item['task']} {item['arm']} rep {item['rep']} | used {used}", flush=True)
        entry = execute(item["task"], item["arm"], item["rep"])
        print(f"    -> {entry['classification']} status={entry.get('status')} pass_rate={entry.get('requirement_pass_rate')} escalated={entry.get('escalated')} time={entry.get('wall_time_s')}s", flush=True)
        
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schedule")
    sub.add_parser("status")
    sub.add_parser("stability")
    sub.add_parser("campaign")
    
    r = sub.add_parser("run")
    r.add_argument("task", choices=TASK_IDS)
    r.add_argument("arm", choices=ARMS)
    r.add_argument("rep", type=int)
    r.add_argument("--pilot", action="store_true")
    
    args = parser.parse_args()
    
    if args.cmd == "schedule":
        if SCHEDULE.exists():
            print("SCHEDULE.json already exists; not overwriting")
            return 1
        SCHEDULE.write_text(json.dumps(make_schedule(), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {SCHEDULE.relative_to(REPO)} (seed {SEED})")
        return 0
        
    if args.cmd == "status":
        runs = [e for e in ledger() if e.get("type") == "run" and not e.get("pilot")]
        print(json.dumps({"completed_runs": len(runs), "usage": usage_so_far(), "budget": BUDGET}, indent=2))
        return 0
        
    if args.cmd == "stability":
        ok, msg = check_ollama_alive()
        print(f"Ollama probe: ok={ok} ({msg})")
        return 0 if ok else 1
        
    if args.cmd == "campaign":
        return campaign()
        
    entry = execute(args.task, args.arm, args.rep, pilot=args.pilot)
    print(json.dumps(entry, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
