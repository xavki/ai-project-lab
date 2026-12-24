"""B1 runner: Gemini Developer alone (control) vs Gemini Developer + Claude Reviewer (treatment).

Not product code. Implements docs/benchmarks/b1/PROTOCOL.md: drives the real Orchestrator in-process (the path of
`ai-lab run --no-plan`) on a fresh temporary copy of each task, then scores the final production files in isolation
(scripts/b1_score.py). Configuration comes from settings overrides (the real .env is never modified) and is asserted
before any model call.

Usage:
  python scripts/b1_benchmark.py schedule                    # write SCHEDULE.json (frozen seed), once
  python scripts/b1_benchmark.py run TASK ARM REP [--pilot]  # one run (ARM: control | treatment)
  python scripts/b1_benchmark.py campaign                    # every pending scheduled run, in order
  python scripts/b1_benchmark.py status                      # progress and budget
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

B1 = REPO / "docs" / "benchmarks" / "b1"
TASKS = B1 / "tasks"
SCHEDULE = B1 / "SCHEDULE.json"
LEDGER = B1 / "ledger.jsonl"
TMP_ROOT = Path(tempfile.gettempdir()) / "ai-lab-b1"

SEED = 20261005
TASK_IDS = [f"T{i}" for i in range(1, 9)]
ARMS = ("control", "treatment")
REPS = 3
DEVELOPER_MODEL = "gemini-3.8-flash"
REVIEWER_MODEL = "claude-opus-5-5"
BUDGET = {"gemini_input_tokens": 3_000_000, "claude_calls": 150}
RESTART_BACKOFF_S = 60
# Amendment A1 (PROTOCOL.md): waits before each retry of a provider call after HTTP 503/429; same model, no fallback,
# identical in both arms. 5 retries, 630 s of waiting at most per call.
RETRY_WAITS_S = (30, 60, 120, 180, 240)

# Frozen configuration (PROTOCOL.md section 2). Arm-specific: only the reviewer.
FROZEN = {
    "MODE": "autonomous", "DEVELOPER_PROVIDER": "gemini", "DEVELOPER_MODEL": DEVELOPER_MODEL, "DEVELOPER_FALLBACK": "",
    "REVIEWER_PROVIDER": "claude_cli", "REVIEWER_MODEL": REVIEWER_MODEL, "REVIEWER_FALLBACK": "",
    "PROVIDER_FALLBACK_ENABLED": "false", "SECURITY_PROVIDER": "", "SECURITY_REVIEW": "phase",
    "NETWORK_ENABLED": "false", "CONTEXT_MODE": "legacy", "TOOL_CALLING_ENABLED": "false",
    "MAX_PHASE_RETRIES": "3", "MAX_ITERATIONS": "4", "DEVELOPER_INVALID_RETRIES": "1",
    "OLLAMA_RESEARCH_ENABLED": "false", "OLLAMA_DEBUG_ENABLED": "false", "OLLAMA_SECURITY_PRECHECK_ENABLED": "false",
    "OLLAMA_SUMMARY_ENABLED": "false", "EVALUATION_ENGINE_ENABLED": "false",
}
SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL")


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


def machine_load() -> dict:
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average"],
                             capture_output=True, text=True, timeout=30, check=False).stdout.strip()
        return {"cpu_load_pct": out or None, "timestamp": now()}
    except (OSError, subprocess.TimeoutExpired):
        return {"cpu_load_pct": None, "timestamp": now()}


# ----------------------------------------------------------------- schedule
def make_schedule() -> list[dict]:
    """Blocks (task, rep) in random order; arm order random inside each block (frozen seed)."""
    rng = random.Random(SEED)
    blocks = [(t, r) for r in range(1, REPS + 1) for t in TASK_IDS]
    rng.shuffle(blocks)
    schedule = []
    for position, (task, rep) in enumerate(blocks, 1):
        arms = list(ARMS)
        rng.shuffle(arms)
        schedule += [{"block": position, "task": task, "rep": rep, "arm": arm} for arm in arms]
    return schedule


# ------------------------------------------------------------- instrumentation
_ROLE: contextvars.ContextVar[str] = contextvars.ContextVar("b1_role", default="?")


def is_transient(exc: BaseException) -> bool:
    """Amendment A1: only HTTP 503 / 429 (and RateLimitError, e.g. a Claude CLI usage limit) are retried."""
    from ai_lab.errors import ProviderError, RateLimitError
    if isinstance(exc, RateLimitError):
        return True
    return isinstance(exc, ProviderError) and (getattr(exc, "status", None) in (429, 503)
                                               or "HTTP 503" in str(exc) or "HTTP 429" in str(exc))


async def call_with_retries(call, attempts: list[dict], *, role: str, provider: str, model: str | None,
                            waits: tuple[int, ...] | None = None, sleep=None):
    """One provider call under amendment A1: same provider instance and model on every attempt; a transient error
    (503/429) waits waits[i] seconds and retries, up to len(waits) retries; any other error, or the last transient
    one, is raised as before (the ProviderChain has no fallback, so the run ends as an infrastructure failure).
    Every attempt is recorded with its error, the wait that preceded it and the final outcome. Only a successful
    response is ever returned, so retries cannot change what the pipeline sees: quality metrics are unaffected."""
    waits = RETRY_WAITS_S if waits is None else waits  # resolved at call time (frozen value above)
    sleep = sleep or asyncio.sleep
    call_id = len({a.get("call_id") for a in attempts})
    waited = 0.0
    for retry in range(len(waits) + 1):
        start = time.monotonic()
        row = {"call_id": call_id, "retry": retry, "role": role, "provider": provider, "model_requested": model,
               "waited_before_s": waited}
        try:
            response = await call()
        except Exception as exc:
            transient = is_transient(exc)
            exhausted = retry == len(waits)
            row.update(ok=False, transient=transient, error=f"{type(exc).__name__}: {str(exc)[:300]}",
                       latency_s=round(time.monotonic() - start, 3),
                       final=not transient or exhausted)
            attempts.append(row)
            if not transient or exhausted:
                raise
            waited = float(waits[retry])
            await sleep(waited)
            continue
        usage = response.usage or None
        row.update(ok=True, final=True, model_reported=response.model, latency_s=round(time.monotonic() - start, 3),
                   usage=usage if usage else "missing", response_chars=len(response.text or ""))
        attempts.append(row)
        return response
    raise AssertionError("unreachable")


class Capture:
    """Every individual provider attempt (not just the chain call), with role, outcome, latency and usage."""

    def __init__(self):
        self.attempts: list[dict] = []

    def install(self):
        from ai_lab.providers.factory import ProviderChain, ProviderFactory
        original_generate, original_create = ProviderChain.generate, ProviderFactory.create.__func__
        capture = self

        async def chain_generate(chain, messages, system=None, json_mode=False):
            token = _ROLE.set(chain.role)
            try:
                return await original_generate(chain, messages, system=system, json_mode=json_mode)
            finally:
                _ROLE.reset(token)

        def create(cls, provider_name, config):
            provider = original_create(cls, provider_name, config)
            if getattr(provider, "_b1_wrapped", False):  # a reused instance: never wrap (and retry) twice
                return provider
            provider._b1_wrapped = True
            inner = provider.generate

            async def generate(messages, model=None, system=None, tools=None, json_mode=False):
                return await call_with_retries(
                    lambda: inner(messages, model=model, system=system, tools=tools, json_mode=json_mode),
                    capture.attempts, role=_ROLE.get(), provider=provider_name, model=model)

            provider.generate = generate
            return provider

        ProviderChain.generate = chain_generate  # type: ignore[method-assign]
        ProviderFactory.create = classmethod(create)  # type: ignore[method-assign,assignment]
        return original_generate, original_create

    @staticmethod
    def uninstall(saved) -> None:
        from ai_lab.providers.factory import ProviderChain, ProviderFactory
        ProviderChain.generate = saved[0]  # type: ignore[method-assign]
        ProviderFactory.create = classmethod(saved[1])  # type: ignore[method-assign,assignment]


def neutral_reviewer():
    """CONTROL: approves without calling any model; empty summary/issues/criteria; never counted as verification."""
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
                                model="b1-control-no-review", criteria=[])

    return NeutralReviewer()


# ----------------------------------------------------------------------- run
def effective_config(settings) -> dict:
    return {k: v for k, v in sorted(settings._env.items())
            if not any(m in k.upper() for m in SECRET_MARKERS) and k.isupper()}


def assert_config(settings, arm: str) -> list[str]:
    """Fail fast, before any model call, if the configuration is not the frozen one."""
    problems = []
    for key, expected in FROZEN.items():
        actual = settings._env.get(key, "")
        if str(actual) != expected:
            problems.append(f"{key}={actual!r} (expected {expected!r})")
    dev = settings.role("developer")
    if (dev.primary.provider, dev.primary.model, list(dev.fallbacks)) != ("gemini", DEVELOPER_MODEL, []):
        problems.append(f"developer chain {dev.primary} {list(dev.fallbacks)}")
    if arm == "treatment":
        rev = settings.role("reviewer")
        if (rev.primary.provider, rev.primary.model, list(rev.fallbacks)) != ("claude_cli", REVIEWER_MODEL, []):
            problems.append(f"reviewer chain {rev.primary} {list(rev.fallbacks)}")
    if settings.evaluation_engine_enabled:
        problems.append("EvaluationEngine is active (must be shadow)")
    return problems


def classify(state, crash: str | None) -> str:
    if crash:
        return "infrastructure_failure"
    if state is None:
        return "infrastructure_failure"
    text = " ".join(str(e.get("message", "")) for e in state.errors) + " " + str(state.stop_reason or "")
    if state.status == "error" and ("All providers failed" in text or "reviewer unavailable" in text
                                    or "ProviderError" in text):
        return "infrastructure_failure"
    return "valid"


def run_one(task: str, arm: str, rep: int, *, pilot: bool = False, attempt: int = 1) -> dict:
    import b1_score

    from ai_lab.config import load_settings
    from ai_lab.execution import Workspace
    from ai_lab.orchestrator import Orchestrator
    from ai_lab.security.scanner import SecurityScanner, blocking
    from ai_lab.vcs import GitManager

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{task}-{arm}-r{rep}-a{attempt}-{stamp}" + ("-pilot" if pilot else "")
    tmp = TMP_ROOT / run_id
    _rmtree(tmp)
    tmp.mkdir(parents=True)
    overrides = dict(FROZEN, WORKSPACES_DIR=str(tmp / "workspaces"), STATE_DIR=str(tmp / "state"),
                     LOGS_DIR=str(tmp / "logs"))
    settings = load_settings(REPO, overrides=overrides, project="b1run")
    problems = assert_config(settings, arm)
    entry: dict = {"type": "run", "run_id": run_id, "task": task, "arm": arm, "rep": rep, "attempt": attempt,
                   "pilot": pilot, "started_at": now(), "product_commit": product_commit(),
                   "machine": machine_load(), "effective_config": effective_config(settings)}
    if problems:
        entry.update(classification="invalid_config", config_problems=problems, finished_at=now())
        _rmtree(tmp)
        return entry
    ws = settings.workspace
    shutil.copytree(TASKS / task / "project", ws)
    git = GitManager(ws)
    git.ensure_repo()
    git.checkpoint("B1 task start")
    goal = (TASKS / task / "goal.md").read_text(encoding="utf-8").strip()
    capture = Capture()
    saved = capture.install()
    console = (tmp / "console.log").open("w", encoding="utf-8")
    reviewer = neutral_reviewer() if arm == "control" else None
    state, crash, start = None, None, time.monotonic()

    def out(line: str) -> None:
        console.write(line + "\n")
        console.flush()

    try:
        orch = Orchestrator(settings, reviewer=reviewer, confirm=lambda _: False, out=out)
        state = asyncio.run(orch.run(goal, use_planner=False))
    except Exception as exc:  # noqa: BLE001 - any crash is classified, never hidden
        crash = f"{type(exc).__name__}: {exc}"
        console.write(traceback.format_exc())
    finally:
        Capture.uninstall(saved)
        console.close()
    entry["wall_time_s"] = round(time.monotonic() - start, 1)
    entry["attempts"] = capture.attempts
    # operational metrics of amendment A1 (never part of the quality score)
    entry["provider_calls"] = len({a["call_id"] for a in capture.attempts})
    entry["retries"] = sum(1 for a in capture.attempts if a["retry"] > 0)
    entry["backoff_wait_s"] = round(sum(a["waited_before_s"] for a in capture.attempts), 1)
    entry["wall_time_excl_backoff_s"] = round(entry["wall_time_s"] - entry["backoff_wait_s"], 1)
    entry["classification"] = classify(state, crash)
    entry["crash"] = crash
    if state is not None:
        entry.update(status=state.status, stop_reason=state.stop_reason, iterations=len(state.iterations),
                     errors=state.errors[-5:],
                     iteration_rows=[{"n": i, "developer": (it.get("developer") or {}).get("model"),
                                      "files": (it.get("developer") or {}).get("files"),
                                      "developer_retries": it.get("developer_retries"),
                                      "tests_passed": (it.get("tests") or {}).get("passed"),
                                      "review_approved": (it.get("review") or {}).get("approved"),
                                      "review_issues": len((it.get("review") or {}).get("issues") or []),
                                      "review_unavailable": it.get("review_unavailable"),
                                      "security_status": (it.get("security") or {}).get("status"),
                                      "verdict": (it.get("verdict") or {}).get("approved")}
                                     for i, it in enumerate(state.iterations, 1)])
    entry["control_stub_calls"] = getattr(reviewer, "calls", None) if reviewer is not None else None
    entry["review_performed"] = arm == "treatment"
    # model identity (requested; Gemini/Claude adapters report the requested id)
    models = {(a["role"], a.get("model_requested")) for a in capture.attempts}
    entry["models_used"] = sorted(f"{r}:{m}" for r, m in models)
    wrong = [m for r, m in models if (r == "developer" and m != DEVELOPER_MODEL) or (r == "reviewer" and m != REVIEWER_MODEL)
             or r not in ("developer", "reviewer")]
    if wrong or (arm == "control" and any(a["role"] == "reviewer" for a in capture.attempts)):
        entry["classification"] = "invalid_model"
        entry["model_problems"] = sorted(map(str, wrong))
    # isolated scoring of the final production files (every run is scored)
    validation = json.loads((B1 / "TASK_VALIDATION.json").read_text(encoding="utf-8"))
    expected = validation[task]["expected_collected"]
    try:
        score = b1_score.score_workspace(TASKS / task, ws, expected_collected=expected)
        entry["score"] = score
        entry["requirement_pass_rate"] = score["requirement_pass_rate"]
        entry["regressions"] = b1_score.regressions(TASKS / task, score)
    except Exception as exc:  # noqa: BLE001
        entry["score"] = {"error": f"{type(exc).__name__}: {exc}"}
        entry["requirement_pass_rate"] = 0.0
        entry["regressions"] = []
    production = [p.relative_to(ws).as_posix() for p in ws.rglob("*.py")
                  if p.is_file() and not any(part in {".git", "tests", "__pycache__", ".project", "graphify-out"}
                                             for part in p.relative_to(ws).parts)
                  and not p.name.startswith("test_")]
    entry["blocking_findings"] = len(blocking(SecurityScanner(Workspace(ws)).scan(production)))
    entry["finished_at"] = now()
    out_dir = B1 / ("pilot" if pilot else "runs")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{run_id}.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False, default=str) + "\n",
                                           encoding="utf-8")
    shutil.copyfile(tmp / "console.log", out_dir / f"{run_id}.console.log")
    _rmtree(tmp)
    return entry


def usage_so_far() -> dict:
    used = {"gemini_input_tokens": 0, "claude_calls": 0}
    for e in ledger():
        for a in e.get("attempts", []):
            u = a.get("usage") if isinstance(a.get("usage"), dict) else {}
            if a.get("provider") == "gemini":
                used["gemini_input_tokens"] += int(u.get("prompt_tokens") or 0)
            if a.get("provider") == "claude_cli":
                used["claude_calls"] += 1
    return used


def summarize(entry: dict) -> dict:
    keep = ("type", "run_id", "task", "arm", "rep", "attempt", "pilot", "started_at", "finished_at",
            "product_commit", "classification", "status", "iterations", "wall_time_s", "requirement_pass_rate",
            "regressions", "blocking_findings", "models_used", "control_stub_calls", "attempts", "provider_calls",
            "retries", "backoff_wait_s", "wall_time_excl_backoff_s", "config_problems",
            "model_problems", "crash")
    return {k: entry.get(k) for k in keep if k in entry}


def execute(task: str, arm: str, rep: int, pilot: bool = False) -> dict:
    """One scheduled run with the restart policy (PROTOCOL.md section 7)."""
    entry = run_one(task, arm, rep, pilot=pilot)
    append_ledger(summarize(entry))
    if entry["classification"] in ("infrastructure_failure", "invalid_model") and not pilot:
        print(f"    {entry['classification']}: restart once after {RESTART_BACKOFF_S}s", flush=True)
        time.sleep(RESTART_BACKOFF_S)
        entry = run_one(task, arm, rep, attempt=2)
        append_ledger(summarize(entry))
    return entry


STABILITY_CALLS, STABILITY_MAX_S, STABILITY_GAP_S, STABILITY_FRESH_S = 5, 30.0, 1800, 3 * 3600


def stability_check() -> dict:
    """STATUS.md criterion: 5 minimal calls to the pinned Developer model, none 503/429, each under 30 s (no retries:
    this measures availability)."""
    from ai_lab.config import load_settings
    from ai_lab.providers.factory import ProviderFactory
    provider = ProviderFactory.create("gemini", load_settings(REPO))
    calls = []

    async def probe():
        for _ in range(STABILITY_CALLS):
            start = time.monotonic()
            try:
                await asyncio.wait_for(provider.generate([{"role": "user", "content": "Reply with: ok"}],
                                                         model=DEVELOPER_MODEL), STABILITY_MAX_S)
                calls.append({"ok": True, "latency_s": round(time.monotonic() - start, 1)})
            except Exception as exc:  # noqa: BLE001 - recorded, decides the check
                calls.append({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}",
                              "latency_s": round(time.monotonic() - start, 1)})

    asyncio.run(probe())
    passed = all(c["ok"] and c["latency_s"] < STABILITY_MAX_S for c in calls)
    entry = {"type": "stability", "at": now(), "epoch": time.time(), "model": DEVELOPER_MODEL, "calls": calls,
             "passed": passed}
    append_ledger(entry)
    return entry


def stability_ok() -> tuple[bool, str]:
    """Two passing checks at least 30 min apart; the latest within the last 3 h; no failed check after it."""
    checks = [e for e in ledger() if e.get("type") == "stability"]
    if not checks or not checks[-1]["passed"]:
        return False, "the latest stability check did not pass"
    if time.time() - checks[-1]["epoch"] > STABILITY_FRESH_S:
        return False, "the latest passing stability check is older than 3 h"
    earlier = [c for c in checks[:-1] if c["passed"] and checks[-1]["epoch"] - c["epoch"] >= STABILITY_GAP_S]
    if not earlier:
        return False, "no earlier passing check at least 30 min before the latest one"
    return True, "stable"


def campaign() -> int:
    ok, why = stability_ok()
    if not ok:
        print(f"NOT STARTED: stability criterion not met ({why})", flush=True)
        return 4
    pilots = [e for e in ledger() if e.get("type") == "run" and e.get("pilot") and e.get("task") == "T5"]
    latest = {arm: next((e for e in reversed(pilots) if e["arm"] == arm), None) for arm in ARMS}
    if not all(p and p["classification"] == "valid" for p in latest.values()):
        print("NOT STARTED: the latest T5 pilots of both arms must be 'valid'", flush=True)
        return 5
    schedule = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    done = {(e["task"], e["arm"], e["rep"]) for e in ledger() if e.get("type") == "run" and not e.get("pilot")}
    for item in schedule:
        key = (item["task"], item["arm"], item["rep"])
        if key in done:
            continue
        used = usage_so_far()
        if any(used[k] >= cap for k, cap in BUDGET.items()):
            print(f"STOP: budget reached {used}", flush=True)
            return 3
        print(f"=== block {item['block']}: {item['task']} {item['arm']} rep {item['rep']} | used {used}", flush=True)
        entry = execute(item["task"], item["arm"], item["rep"])
        print(f"    -> {entry['classification']} status={entry.get('status')} "
              f"score={entry.get('requirement_pass_rate')} iterations={entry.get('iterations')} "
              f"time={entry.get('wall_time_s')}s", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schedule")
    sub.add_parser("campaign")
    sub.add_parser("status")
    sub.add_parser("stability")
    r = sub.add_parser("run")
    r.add_argument("task", choices=TASK_IDS)
    r.add_argument("arm", choices=ARMS)
    r.add_argument("rep", type=int)
    r.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.cmd == "schedule":
        if SCHEDULE.exists():
            print("SCHEDULE.json already exists (frozen); not overwriting")
            return 1
        SCHEDULE.write_text(json.dumps(make_schedule(), indent=1) + "\n", encoding="utf-8")
        print(f"wrote {SCHEDULE.relative_to(REPO)} (seed {SEED})")
        return 0
    if args.cmd == "status":
        runs = [e for e in ledger() if e.get("type") == "run" and not e.get("pilot")]
        print(json.dumps({"runs": len(runs), "valid": sum(e["classification"] == "valid" for e in runs),
                          "used": usage_so_far(), "budget": BUDGET}, indent=2))
        return 0
    if args.cmd == "stability":
        entry = stability_check()
        print(json.dumps(entry, indent=1))
        print("stability criterion:", stability_ok())
        return 0 if entry["passed"] else 1
    if args.cmd == "campaign":
        return campaign()
    entry = execute(args.task, args.arm, args.rep, pilot=args.pilot)
    print(json.dumps(summarize(entry), indent=1, default=str)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
