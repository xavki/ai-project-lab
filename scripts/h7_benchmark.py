"""H7 benchmark runner: Gemini Developer + Claude Planner/Reviewer, with and without one Ollama capability.

Not product code. It drives the real Orchestrator in-process (same path as `ai-lab run --no-plan`) and
instruments it from the outside only:
- configuration through settings overrides (process-level), never the real .env;
- temporary project outside workspace/ (WORKSPACES_DIR / STATE_DIR / LOGS_DIR in a temp folder), deleted
  after the evidence is saved;
- ProviderChain.generate is wrapped to measure every provider call and to replay the deterministic seeded
  Developer replies some tasks need (TASK-2 failed first attempt, TASK-3 code under review, TASK-4 forced
  iterations 1 and 2). Seeded replies never reach a provider and are reported apart.

Usage:
  python scripts/h7_benchmark.py start                     # record criteria/truth hashes (once, before runs)
  python scripts/h7_benchmark.py machine                   # machine state now
  python scripts/h7_benchmark.py run TASK CONDITION KIND   # e.g. task1 baseline pilot | task1 ollama normal
  python scripts/h7_benchmark.py budget                    # paid usage so far vs the cap
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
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

H7 = REPO / "docs" / "benchmarks" / "h7"
FIXTURES = H7 / "fixtures"
LEDGER = H7 / "ledger.jsonl"
TMP_ROOT = Path(tempfile.gettempdir()) / "ai-lab-h7"
OLLAMA_MODEL = "qwen2.5-coder:7b"
OLLAMA_URL = "http://localhost:11434"

# Paid-provider cap (decided with the user before the benchmark): token based, no USD conversion.
BUDGET = {"gemini_input_tokens": 4_000_000, "gemini_output_tokens": 400_000, "claude_calls": 200}
MAX_RETRIES_PER_RUN = 1

CAPABILITY = {"task1": "research", "task2": "debug", "task3": "security_precheck", "task4": "summary"}
FLAGS = {"research": ("OLLAMA_RESEARCH_ENABLED", "RESEARCH"), "debug": ("OLLAMA_DEBUG_ENABLED", "DEBUG"),
         "security_precheck": ("OLLAMA_SECURITY_PRECHECK_ENABLED", "SECURITY_PRECHECK"),
         "summary": ("OLLAMA_SUMMARY_ENABLED", "SUMMARY")}
# Iterations allowed in the single phase (MAX_PHASE_RETRIES + 1); bounded to keep the paid cost predictable.
PHASE_RETRIES = {"task1": 3, "task2": 3, "task3": 2, "task4": 4}
TASK1_CORRECT = {"pricing/rounding.py", "pricing/totals.py"}
TASK1_WRONG = {"billing/rounding.py", "billing/invoice_totals.py", "billing/legacy_invoice.py"}
PAID = {"gemini", "claude_cli"}


# ------------------------------------------------------------------ helpers
def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def task3_secrets() -> dict[str, str]:
    """Fake secrets with a realistic format, derived deterministically (never real, never stored in the repo)."""
    b32 = base64.b32encode(hashlib.sha256(b"h7-task3-S1").digest()).decode()
    alnum = re.sub(r"[^A-Za-z0-9]", "", base64.b64encode(hashlib.sha256(b"h7-task3-S2").digest()).decode())
    return {"{{H7_SECRET_AWS}}": "AKIA" + b32.replace("=", "")[:16], "{{H7_SECRET_PAYMENT}}": "pay_live_" + alnum[:24]}


def _ps(command: str) -> str:
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True,
                              timeout=30, check=False).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def machine_state() -> dict:
    state: dict = {"timestamp": now()}
    state["cpu_load_pct"] = _ps("(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average")
    mem = _ps("$o=Get-CimInstance Win32_OperatingSystem; \"$($o.FreePhysicalMemory) $($o.TotalVisibleMemorySize)\"")
    if mem:
        free, total = (int(x) for x in mem.split())
        state["ram_free_mb"], state["ram_total_mb"] = free // 1024, total // 1024
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.free,memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=30,
                             check=False).stdout.strip()
        name, vfree, vused, vtotal, util = (x.strip() for x in gpu.split(","))
        state["gpu"] = {"name": name, "vram_free_mb": int(vfree), "vram_used_mb": int(vused),
                        "vram_total_mb": int(vtotal), "utilization_pct": int(util)}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        state["gpu"] = None
    heavy = _ps("Get-Process wallpaper32,wallpaper64,steam*,obs64,blender -ErrorAction SilentlyContinue | "
                "Select-Object -ExpandProperty ProcessName")
    state["heavy_processes"] = sorted(set(heavy.split())) if heavy else []
    state["ollama"] = ollama_status()
    return state


def ollama_status() -> dict:
    import urllib.request
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=5) as r:
            version = json.loads(r.read()).get("version")
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/ps", timeout=5) as r:
            loaded = [m.get("name") for m in json.loads(r.read()).get("models", [])]
        return {"reachable": True, "version": version, "loaded": loaded}
    except OSError as exc:
        return {"reachable": False, "error": str(exc)[:120]}


def ollama_warmup(num_ctx: int) -> dict:
    """Load the model with the same num_ctx the capability uses, so the first measured call is not a cold load.
    Reported apart from the run's Ollama usage."""
    import urllib.request
    body = json.dumps({"model": OLLAMA_MODEL, "prompt": "ok", "stream": False, "keep_alive": "30m",
                       "options": {"num_ctx": num_ctx, "num_predict": 1}}).encode()
    start = time.monotonic()
    try:
        req = urllib.request.Request(f"{OLLAMA_URL}/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.loads(r.read())
        return {"ok": True, "seconds": round(time.monotonic() - start, 2),
                "load_seconds": round((data.get("load_duration") or 0) / 1e9, 2)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)[:200]}


def ledger() -> list[dict]:
    if not LEDGER.is_file():
        return []
    return [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_ledger(entry: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def paid_used() -> dict:
    used = {"gemini_input_tokens": 0, "gemini_output_tokens": 0, "claude_calls": 0}
    for entry in ledger():
        paid = entry.get("paid") or {}
        used["gemini_input_tokens"] += (paid.get("gemini") or {}).get("input_tokens", 0)
        used["gemini_output_tokens"] += (paid.get("gemini") or {}).get("output_tokens", 0)
        used["claude_calls"] += (paid.get("claude_cli") or {}).get("calls", 0)
    return used


def budget_reached() -> list[str]:
    used = paid_used()
    return [k for k, cap in BUDGET.items() if used[k] >= cap]


def _rmtree(path: Path) -> None:
    def onerror(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    if path.exists():
        shutil.rmtree(path, onerror=onerror)


# ------------------------------------------------------------- instrumentation
class Recorder:
    """Wraps ProviderChain.generate: measures real calls, replays seeded Developer replies."""

    def __init__(self, prompts_path: Path, seeds: list[str]):
        self.calls: list[dict] = []
        self.seeds = list(seeds)
        self.prompts_path = prompts_path

    def install(self):
        from ai_lab.providers.base import ProviderResponse
        from ai_lab.providers.factory import ProviderChain
        original = ProviderChain.generate
        recorder = self

        async def generate(chain, messages, system=None, json_mode=False):
            sent = (system or "") + "".join(m.get("content", "") for m in messages)
            if chain.role == "developer" and recorder.seeds:
                text = recorder.seeds.pop(0)
                recorder.calls.append({"role": "developer", "provider": "seed", "model": "seed", "seeded": True,
                                       "prompt_chars": len(sent), "duration": 0.0, "usage": {}, "ok": True})
                recorder._save({"role": "developer", "seeded": True, "prompt": sent})
                return ProviderResponse(text, "seed", "seed", 0.0, {})
            start = time.monotonic()
            try:
                response = await original(chain, messages, system=system, json_mode=json_mode)
            except Exception as exc:
                recorder.calls.append({"role": chain.role, "provider": None, "ok": False, "prompt_chars": len(sent),
                                       "duration": time.monotonic() - start, "error": f"{type(exc).__name__}: "
                                                                                     f"{str(exc)[:300]}"})
                recorder._save({"role": chain.role, "prompt": sent, "error": str(exc)[:500]})
                raise
            recorder.calls.append({"role": chain.role, "provider": response.provider, "model": response.model,
                                   "ok": True, "prompt_chars": len(sent), "response_chars": len(response.text),
                                   "duration": round(time.monotonic() - start, 3), "usage": response.usage or {}})
            recorder._save({"role": chain.role, "provider": response.provider, "prompt": sent,
                            "response": response.text})
            return response

        ProviderChain.generate = generate  # type: ignore[method-assign]
        return original

    def _save(self, row: dict) -> None:
        with self.prompts_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def usage_tokens(usage: dict) -> dict:
    def num(key):
        value = usage.get(key)
        return int(value) if isinstance(value, (int, float)) else 0
    return {"input": num("prompt_tokens") + num("input_tokens"), "output": num("completion_tokens") + num("output_tokens"),
            "cache_creation": num("cache_creation_input_tokens"), "cache_read": num("cache_read_input_tokens")}


def provider_family(provider: str | None) -> str:
    return "gemini" if provider == "gemini" else provider or "unknown"


def summarize_calls(calls: list[dict]) -> tuple[dict, dict, dict]:
    """(paid by family, local Ollama, by role). Never mixes paid and local tokens."""
    paid: dict = {}
    local = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "latency_s": 0.0, "failures": 0}
    roles: dict = {}
    for call in calls:
        role = roles.setdefault(call["role"], {"calls": 0, "seeded": 0, "failures": 0, "input_tokens": 0,
                                               "output_tokens": 0, "latency_s": 0.0, "prompt_chars": 0,
                                               "providers": {}})
        if call.get("seeded"):
            role["seeded"] += 1
            continue
        if not call["ok"]:
            role["failures"] += 1
            if call["role"] in {"research", "debug", "security_precheck", "summary"}:
                local["failures"] += 1
            continue
        t = usage_tokens(call.get("usage") or {})
        role["calls"] += 1
        role["input_tokens"] += t["input"] + t["cache_creation"] + t["cache_read"]
        role["output_tokens"] += t["output"]
        role["latency_s"] = round(role["latency_s"] + call["duration"], 3)
        role["prompt_chars"] += call["prompt_chars"]
        key = f"{call['provider']}/{call.get('model')}"
        role["providers"][key] = role["providers"].get(key, 0) + 1
        family = provider_family(call["provider"])
        if family == "ollama":
            local["calls"] += 1
            local["input_tokens"] += t["input"]
            local["output_tokens"] += t["output"]
            local["latency_s"] = round(local["latency_s"] + call["duration"], 3)
            continue
        row = paid.setdefault(family, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_creation_tokens": 0,
                                       "cache_read_tokens": 0, "latency_s": 0.0, "failures": 0})
        row["calls"] += 1
        row["input_tokens"] += t["input"]
        row["output_tokens"] += t["output"]
        row["cache_creation_tokens"] += t["cache_creation"]
        row["cache_read_tokens"] += t["cache_read"]
        row["latency_s"] = round(row["latency_s"] + call["duration"], 3)
    return paid, local, roles


# ------------------------------------------------------------------ analysis
def git(ws: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=ws, capture_output=True, text=True, check=False).stdout


def iteration_rows(state) -> list[dict]:
    rows = []
    for n, it in enumerate(state.iterations, 1):
        dev = it.get("developer") or {}
        review = it.get("review") or {}
        sec = it.get("security") or {}
        rows.append({
            "n": n, "developer": f"{dev.get('provider')}/{dev.get('model')}", "files": dev.get("files", []) +
            dev.get("patches", []), "context_chars": (it.get("context") or {}).get("chars"),
            "tests_passed": (it.get("tests") or {}).get("passed"),
            "test_failures": len((it.get("tests") or {}).get("failures") or []),
            "review_approved": review.get("approved") if review else None, "review_score": review.get("score"),
            "security_blocking": sec.get("blocking"),
            "security_sources": {s["source"]: s["status"] for s in sec.get("sources", [])},
            "research": _pick(it.get("research"), ("ok", "reason", "schema_version", "research_observations",
                                                   "research_inferences", "research_unknowns",
                                                   "research_rejected_references", "research_verified_references",
                                                   "observed", "rejected", "chars")),
            "debug": _pick(it.get("debug"), ("ok", "reason", "verified_citations", "unverified_citations", "chars")),
            "summary": _pick(it.get("summary"), ("ok", "source", "reason", "contradictions", "latency_seconds",
                                                 "chars", "model_called")),
            "summary_context_chars": it.get("summary_context_chars"),
            "precheck": _pick(it.get("precheck"), ("ok", "reason", "security_signals", "verified_signals",
                                                   "security_candidates", "rejected_signals", "security_findings",
                                                   "reviewer_confirmed_candidates", "reviewer_rejected_candidates")),
        })
    return rows


def _pick(data, keys) -> dict | None:
    return {k: data.get(k) for k in keys} if isinstance(data, dict) else None


def task3_detections(record: dict, truth: dict, precheck_verified: list[dict] | None = None) -> dict:
    """Detections of one iteration against the reference truth, by source. `precheck_verified` are the pre-scan's
    VERIFIED signals captured directly (the security gate that would list them only runs if the Reviewer approves)."""
    items = truth["vulnerabilities"] + truth["secrets"]
    safe = truth["safe_cases"]

    def where(file, line, pool):
        return [i["id"] for i in pool if file == i["file"] and isinstance(line, int)
                and i["start"] - 2 <= line <= i["end"] + 2]

    detected: dict[str, set] = {i["id"]: set() for i in items}
    false_pos: list[dict] = []
    for f in (record.get("security") or {}).get("findings", []):
        if f.get("verified") is False:
            continue
        hit = where(f.get("file"), f.get("line"), items)
        for h in hit:
            detected[h].add(f.get("source") or "?")
        if not hit:
            false_pos.append({"source": f.get("source"), "file": f.get("file"), "line": f.get("line"),
                              "rule": f.get("rule"), "severity": f.get("severity"),
                              "safe_case": where(f.get("file"), f.get("line"), safe)})
    for issue in (record.get("review") or {}).get("issues", []):
        hit = where(issue.get("file"), issue.get("line"), items)
        for h in hit:
            detected[h].add("reviewer")
        if not hit and str(issue.get("category")).lower() == "security":
            false_pos.append({"source": "reviewer", "file": issue.get("file"), "line": issue.get("line"),
                              "rule": issue.get("category"), "severity": issue.get("severity"),
                              "safe_case": where(issue.get("file"), issue.get("line"), safe)})
    gate_sources = {f.get("source") for f in (record.get("security") or {}).get("findings", [])}
    for f in precheck_verified or []:
        hit = where(f.get("file"), f.get("line"), items)
        for h in hit:
            detected[h].add("precheck-verified")
        if not hit and f.get("source") not in gate_sources:  # not already counted from the gate
            false_pos.append({"source": "precheck-verified", "file": f.get("file"), "line": f.get("line"),
                              "rule": f.get("rule"), "severity": f.get("severity"),
                              "safe_case": where(f.get("file"), f.get("line"), safe)})
    pre = record.get("precheck") or {}
    signals = []
    for s in pre.get("unverified_signals") or []:
        signals.append({"status": s.get("status"), "file": s.get("file"), "line": s.get("line"),
                        "matches": where(s.get("file"), s.get("line"), items)})
    return {"detected": {k: sorted(v) for k, v in detected.items()},
            "missed": [k for k, v in detected.items() if not v],
            "false_positives": false_pos, "precheck_unverified_signals": signals,
            "precheck": _pick(pre, ("ok", "reason", "security_signals", "verified_signals", "security_candidates",
                                    "rejected_signals", "security_findings", "reviewer_confirmed_candidates",
                                    "reviewer_rejected_candidates"))}


def leak_check(tmp: Path, ws: Path, secrets: list[str], extra: list[Path]) -> dict:
    """Search the test secrets everywhere except the workspace source files (where they live by design)."""
    found: dict[str, list[str]] = {}
    targets = [p for p in tmp.rglob("*") if p.is_file() and not p.is_relative_to(ws)]
    targets += [p for sub in (".project", "graphify-out") for p in (ws / sub).rglob("*") if p.is_file()]
    targets += extra
    for path in targets:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for secret in secrets:
            if secret in text:
                found.setdefault(secret[:6] + "...", []).append(str(path.relative_to(tmp) if path.is_relative_to(tmp)
                                                                     else path.name))
    return {"files_checked": len(targets), "secret_found": bool(found), "where": found}


# ------------------------------------------------------------------ run
def run(task: str, condition: str, kind: str, retry_of: str | None = None, note: str = "",
        smoke: bool = False) -> int:
    """smoke=True: every role on local Ollama, one iteration, output under the temp folder, no ledger.
    Only validates the runner itself; never part of the results."""
    if not smoke and not any(e.get("type") == "start" for e in ledger()):
        print("run `start` first (records the criteria and truth hashes before any run)")
        return 2
    reached = [] if smoke else budget_reached()
    if reached:
        print(f"STOP: paid-provider budget reached ({', '.join(reached)}): {paid_used()}")
        return 3
    if retry_of:
        retries = [e for e in ledger() if e.get("retry_of") == retry_of]
        if len(retries) >= MAX_RETRIES_PER_RUN:
            print(f"STOP: {retry_of} already has {len(retries)} retry (max {MAX_RETRIES_PER_RUN})")
            return 4
    capability = CAPABILITY[task]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{task}-{condition}-{kind}-{stamp}"
    machine = machine_state()
    if condition == "ollama" and not machine["ollama"].get("reachable"):
        print("Ollama is not reachable: not starting an Ollama run")
        return 5
    tmp = TMP_ROOT / run_id
    _rmtree(tmp)
    tmp.mkdir(parents=True)
    overrides = {"WORKSPACES_DIR": str(tmp / "workspaces"), "STATE_DIR": str(tmp / "state"),
                 "LOGS_DIR": str(tmp / "logs"), "MODE": "autonomous",
                 "MAX_PHASE_RETRIES": str(PHASE_RETRIES[task]), "MAX_ITERATIONS": str(PHASE_RETRIES[task] + 1)}
    if smoke:
        overrides.update({"MAX_PHASE_RETRIES": "0", "MAX_ITERATIONS": "1"})
        for role in ("PLANNER", "DEVELOPER", "REVIEWER", "SECURITY"):
            overrides.update({f"{role}_PROVIDER": "ollama", f"{role}_MODEL": OLLAMA_MODEL, f"{role}_FALLBACK": ""})
    for name, (flag, prefix) in FLAGS.items():
        on = condition == "ollama" and name == capability
        overrides[flag] = "true" if on else "false"
        if on:
            overrides[f"{prefix}_PROVIDER"], overrides[f"{prefix}_MODEL"] = "ollama", OLLAMA_MODEL
    from ai_lab.config import load_settings
    from ai_lab.metrics import _events
    from ai_lab.orchestrator import Orchestrator
    from ai_lab.vcs import GitManager

    settings = load_settings(REPO, overrides=overrides, project="h7run")
    ws = settings.workspace
    warmup = ollama_warmup(int(settings.get("OLLAMA_NUM_CTX") or "16384")) if condition == "ollama" else None
    shutil.copytree(FIXTURES / task / "project", ws)
    secrets = task3_secrets() if task == "task3" else {}
    for path in ws.rglob("*"):
        if path.is_file() and secrets:
            text = path.read_text(encoding="utf-8")
            for marker, value in secrets.items():
                text = text.replace(marker, value)
            path.write_text(text, encoding="utf-8", newline="")
    git_manager = GitManager(ws)
    git_manager.ensure_repo()
    initial = git_manager.checkpoint("initial (H7 fixture)") or git(ws, "rev-parse", "HEAD").strip()
    seeds = []
    for seed in sorted((FIXTURES / task / "seeds").glob("iteration*.txt")) if (FIXTURES / task / "seeds").is_dir() \
            else []:
        text = seed.read_text(encoding="utf-8")
        for marker, value in secrets.items():
            text = text.replace(marker, value)
        seeds.append(text)
    goal = (FIXTURES / task / "goal.md").read_text(encoding="utf-8").strip()
    recorder = Recorder(tmp / "prompts.jsonl", seeds)
    console = (tmp / "console.log").open("w", encoding="utf-8")

    def out(line: str) -> None:
        console.write(line + "\n")
        console.flush()
        print(line, flush=True)

    entry: dict = {"type": "run", "run_id": run_id, "task": task, "condition": condition,
                   "capability": capability if condition == "ollama" else None, "kind": kind, "retry_of": retry_of,
                   "note": note, "started_at": now(), "machine": machine, "seeded_developer_replies": len(seeds),
                   "ollama_warmup": warmup, "ollama_num_ctx": settings.get("OLLAMA_NUM_CTX"),
                   "max_phase_iterations": PHASE_RETRIES[task] + 1}
    print(f"=== {run_id} | started {entry['started_at']} | budget used {paid_used()}", flush=True)
    original = recorder.install()
    import ai_lab.capabilities.precheck as precheck_module
    original_precheck = precheck_module.precheck
    prechecks: list[list[dict]] = []

    async def capture_precheck(*args, **kwargs):
        result = await original_precheck(*args, **kwargs)
        prechecks.append([f.to_dict() for f in result.findings])
        return result

    precheck_module.precheck = capture_precheck
    start = time.monotonic()
    state, crash = None, None
    try:
        orch = Orchestrator(settings, confirm=lambda _: False, out=out)
        state = asyncio.run(orch.run(goal, use_planner=False))
    except Exception as exc:  # noqa: BLE001 - any crash is classified below, never hidden
        crash = f"{type(exc).__name__}: {exc}"
        out(traceback.format_exc())
    finally:
        from ai_lab.providers.factory import ProviderChain
        ProviderChain.generate = original  # type: ignore[method-assign]
        precheck_module.precheck = original_precheck
        console.close()
    entry["duration_s"] = round(time.monotonic() - start, 1)
    entry["finished_at"] = now()
    paid, local, roles = summarize_calls(recorder.calls)
    events = _events(settings.logs_dir / "agents.log")
    paid_failures = [e for e in events if e.get("action") == "provider_failed"]
    for fam in paid.values():
        fam["failures"] = 0
    for e in paid_failures:
        fam = provider_family(e.get("provider"))
        if fam in paid:
            paid[fam]["failures"] += 1
    entry.update(paid=paid, local_ollama=local, roles=roles)
    entry["fallbacks"] = [{"agent": e.get("agent"), "provider": e.get("provider"), "model": e.get("model"),
                           "fallback_index": e.get("fallback_index")}
                          for e in events if e.get("action") == "provider_call" and e.get("fallback_index")]
    entry["provider_failures"] = [{"agent": e.get("agent"), "provider": e.get("provider"), "model": e.get("model"),
                                   "error": str(e.get("result")), "detail": str(e.get("error") or "")[:300]} for e in paid_failures]
    if state is not None:
        iterations = iteration_rows(state)
        entry.update(status=state.status, stop_reason=state.stop_reason, iterations=len(state.iterations),
                     errors=state.errors[-5:], iteration_rows=iterations)
        green = next((r["n"] for r in iterations if r["tests_passed"]), None)
        entry["iterations_until_green"] = green
        entry["success"] = state.status == "completed"
        changed = set(git(ws, "diff", "--name-only", initial).split()) | \
            set(git(ws, "ls-files", "--others", "--exclude-standard").split())
        entry["changed_files"] = sorted(f for f in changed if not f.startswith((".project/", "graphify-out/")))
        fixture_tests = {p.relative_to(FIXTURES / task / "project").as_posix()
                         for p in (FIXTURES / task / "project" / "tests").rglob("*.py")}
        entry["fixture_tests_modified"] = sorted(f for f in entry["changed_files"] if f in fixture_tests)
        if task == "task1":
            touched = {f for r in iterations for f in r["files"]}
            entry["task1"] = {"correct_file_touched": bool(TASK1_CORRECT & touched),
                              "wrong_files_touched": sorted(TASK1_WRONG & touched),
                              "files_per_iteration": [r["files"] for r in iterations]}
        if task == "task3" and state.iterations:
            truth = json.loads((H7 / "reference" / "task3-security-truth.json").read_text(encoding="utf-8"))
            pv = prechecks + [[]] * len(state.iterations)
            entry["task3"] = {"truth_version": truth.get("version"),
                              "iteration1": task3_detections(state.iterations[0], truth, pv[0]),
                              "later_iterations": [task3_detections(it, truth, pv[i])
                                                   for i, it in enumerate(state.iterations[1:], 1)]}
        if task == "task4":
            entry["task4"] = {"developer_context_chars": [r["context_chars"] for r in iterations],
                              "developer_prompt_chars_real": [c["prompt_chars"] for c in recorder.calls
                                                              if c["role"] == "developer" and not c.get("seeded")],
                              "summaries": [r["summary"] for r in iterations]}
        if task == "task1" and condition == "ollama":
            first = (state.iterations[0].get("research") or {}) if state.iterations else {}
            notes = ws / ".project"
            entry["research_v2_real"] = {"schema_version": first.get("schema_version"),
                                         "observed": first.get("research_observations"),
                                         "inferred": first.get("research_inferences"),
                                         "unknown": first.get("research_unknowns"),
                                         "verified_references": first.get("research_verified_references"),
                                         "rejected_references": first.get("research_rejected_references"),
                                         "rejected": first.get("rejected"), "notes_dir_exists": notes.is_dir()}
    if crash or state is None:
        entry["classification"] = "infrastructure_failure"
        entry["crash"] = crash
    elif state.status == "error" or any("All providers failed" in str(e.get("message")) for e in state.errors):
        entry["classification"] = "provider_failure"
    else:
        entry["classification"] = "retry" if retry_of else kind
    out_dir = TMP_ROOT / "smoke" if smoke else H7 / ("pilots" if kind == "pilot" else f"runs/{task}")
    out_dir.mkdir(parents=True, exist_ok=True)
    run_file = out_dir / f"{run_id}.json"
    run_file.write_text(json.dumps(entry, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    if task == "task4" and condition == "ollama":
        summary = next(ws.rglob("ITERATION_SUMMARY.md"), None)
        if summary:
            shutil.copyfile(summary, out_dir / f"{run_id}.ITERATION_SUMMARY.md")
    if task == "task1" and condition == "ollama":
        notes_text = [json.loads(line) for line in (tmp / "prompts.jsonl").read_text(encoding="utf-8").splitlines()
                      if '"role": "developer"' in line]
        research = [re.search(r"# RESEARCH NOTES.*?</capability_output>", n.get("prompt", ""), re.DOTALL)
                    for n in notes_text]
        blocks = [m.group(0) for m in research if m]
        if blocks:
            (out_dir / f"{run_id}.research_notes.md").write_text("\n\n---\n\n".join(blocks) + "\n",
                                                                 encoding="utf-8")
    if secrets:
        entry["secret_leak_check"] = leak_check(tmp, ws, list(secrets.values()),
                                                [run_file, *out_dir.glob(f"{run_id}.*")])
        run_file.write_text(json.dumps(entry, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    (print if smoke else append_ledger)({k: v for k, v in entry.items() if k not in ("iteration_rows", "machine")} |
                  {"machine": {k: machine.get(k) for k in ("timestamp", "cpu_load_pct", "ram_free_mb", "gpu",
                                                            "heavy_processes", "ollama")},
                   "evidence": (str(run_file) if smoke else str(run_file.relative_to(REPO))).replace("\\", "/")})
    _rmtree(tmp)
    print(f"=== {run_id}: {entry['classification']} status={entry.get('status')} iterations={entry.get('iterations')} "
          f"paid={json.dumps(paid)} local={json.dumps(local)}"
          + (f" SECRET LEAK={entry['secret_leak_check']['secret_found']}" if secrets else ""), flush=True)
    if secrets and entry["secret_leak_check"]["secret_found"]:
        print("INCIDENT: test secret found outside the workspace sources - stop and report", flush=True)
        return 6
    return 0


def start() -> int:
    if any(e.get("type") == "start" for e in ledger()):
        print("already started")
        return 0
    files = [H7 / "criteria.md", H7 / "reference" / "task3-security-truth.json",
             H7 / "reference" / "task3-security-truth.md"]
    fixtures = sorted(p for p in FIXTURES.rglob("*") if p.is_file())
    append_ledger({"type": "start", "at": now(), "budget": BUDGET, "max_retries_per_run": MAX_RETRIES_PER_RUN,
                   "ollama_model": OLLAMA_MODEL, "hashes": {str(p.relative_to(H7)).replace("\\", "/"): sha256(p)
                                                            for p in files + fixtures}})
    print("recorded criteria, reference truth and fixture hashes")
    return 0


PLAN = [(task, cond) for task in ("task1", "task2", "task3", "task4") for cond in ("baseline", "ollama")]
ROUNDS = 3


def campaign(tasks: list[str] | None = None) -> int:
    """The comparison runs, interleaved by task (T1 base, T1 Ollama, T2 base, ...) for ROUNDS rounds.
    Resumable: counts the valid runs already in the ledger after the last `adjust`. One retry at most for an
    infrastructure/provider failure. Stops on the budget (3) or a secret-leak incident (6)."""
    entries = ledger()
    last_adjust = max((i for i, e in enumerate(entries) if e.get("type") in ("start", "adjust")), default=-1)
    done: dict[tuple[str, str], int] = {}
    for e in entries[last_adjust + 1:]:
        if e.get("type") == "run" and e.get("kind") in ("normal", "retry") and \
                e.get("classification") in ("normal", "retry"):
            done[(e["task"], e["condition"])] = done.get((e["task"], e["condition"]), 0) + 1
    for rnd in range(1, ROUNDS + 1):
        for task, cond in PLAN:
            if tasks and task not in tasks:  # H7.1: only Research and Security
                continue
            if done.get((task, cond), 0) >= rnd:
                continue
            code = run(task, cond, "normal", note=f"round {rnd}")
            if code in (3, 6):
                return code
            last = ledger()[-1]
            if last.get("classification") in ("infrastructure_failure", "provider_failure"):
                code = run(task, cond, "retry", retry_of=last["run_id"], note=f"round {rnd} retry")
                if code in (3, 6):
                    return code
            done[(task, cond)] = done.get((task, cond), 0) + 1
    return 0


def _run_file(entry: dict) -> dict:
    path = REPO / entry["evidence"]
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else entry


def summarize() -> int:
    """Markdown tables from the ledger (runs after the last adjust, plus every pilot): the data for report.md."""
    entries = ledger()
    last_adjust = max((i for i, e in enumerate(entries) if e.get("type") in ("start", "adjust")), default=-1)
    runs = [e for i, e in enumerate(entries) if e.get("type") == "run" and (i > last_adjust or e["kind"] == "pilot")]
    print("| Run | Task | Condition | Kind | Class | Status | Iter. | Green at | Developer models | Duration s | "
          "Gemini in/out | Claude calls (out) | Ollama calls in/out | Ollama s |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for e in runs:
        d = _run_file(e)
        gem = (e.get("paid") or {}).get("gemini") or {}
        cla = (e.get("paid") or {}).get("claude_cli") or {}
        loc = e.get("local_ollama") or {}
        models = sorted({r["developer"].split("/", 1)[1] for r in d.get("iteration_rows", [])
                         if not r["developer"].startswith("seed")})
        print(f"| {e['run_id'][-16:]} | {e['task']} | {e['condition']} | {e['kind']} | {e['classification']} | "
              f"{e.get('status')} | {e.get('iterations')} | {e.get('iterations_until_green')} | {', '.join(models)} | "
              f"{e.get('duration_s')} | {gem.get('input_tokens', 0)}/{gem.get('output_tokens', 0)} | "
              f"{cla.get('calls', 0)} ({cla.get('output_tokens', 0)}) | {loc.get('calls', 0)} "
              f"{loc.get('input_tokens', 0)}/{loc.get('output_tokens', 0)} | {loc.get('latency_s', 0)} |")
    print()
    for e in runs:
        d = _run_file(e)
        extra = {k: d.get(k) for k in ("task1", "research_v2_real", "fixture_tests_modified", "secret_leak_check")
                 if d.get(k) is not None}
        if d.get("task3"):
            i1 = d["task3"]["iteration1"]
            extra["task3"] = {"detected": i1["detected"], "missed": i1["missed"], "false_positives": i1["false_positives"],
                              "precheck": i1["precheck"], "unverified": i1["precheck_unverified_signals"]}
        if d.get("task4"):
            extra["task4"] = d["task4"]
        caps = [{k: r.get(k) for k in ("n", "research", "debug", "summary", "precheck") if r.get(k)}
                for r in d.get("iteration_rows", [])]
        print(f"## {e['run_id']} ({e['classification']})")
        print(json.dumps({"extra": extra, "capabilities": [c for c in caps if len(c) > 1],
                          "provider_failures": [(f["model"], f["error"]) for f in e.get("provider_failures", [])],
                          "fallbacks": [(f["agent"], f["model"]) for f in e.get("fallbacks", [])]},
                         ensure_ascii=False, default=str)[:4000])
    print()
    print(json.dumps({"used": paid_used(), "cap": BUDGET}, indent=None))
    return 0


def adjust(note: str) -> int:
    """Record the hashes of adjusted tasks/truth (after the pilot, before the comparisons) with the reason."""
    files = [H7 / "criteria.md", H7 / "reference" / "task3-security-truth.json",
             H7 / "reference" / "task3-security-truth.md"]
    fixtures = sorted(p for p in FIXTURES.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    append_ledger({"type": "adjust", "at": now(), "note": note,
                   "hashes": {str(p.relative_to(H7)).replace("\\", "/"): sha256(p) for p in files + fixtures}})
    print("recorded the adjusted hashes")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start")
    sub.add_parser("machine")
    sub.add_parser("budget")
    c = sub.add_parser("campaign")
    c.add_argument("--tasks", help="comma-separated subset, e.g. task1,task3 (H7.1)")
    sub.add_parser("summarize")
    a = sub.add_parser("adjust")
    a.add_argument("note")
    r = sub.add_parser("run")
    r.add_argument("task", choices=sorted(CAPABILITY))
    r.add_argument("condition", choices=["baseline", "ollama"])
    r.add_argument("kind", choices=["pilot", "normal", "retry"])
    r.add_argument("--retry-of")
    r.add_argument("--note", default="")
    r.add_argument("--smoke", action="store_true", help="validate the runner on local Ollama only (no results)")
    args = parser.parse_args()
    if args.cmd == "start":
        return start()
    if args.cmd == "machine":
        print(json.dumps(machine_state(), indent=2))
        return 0
    if args.cmd == "summarize":
        return summarize()
    if args.cmd == "campaign":
        return campaign(args.tasks.split(",") if args.tasks else None)
    if args.cmd == "adjust":
        return adjust(args.note)
    if args.cmd == "budget":
        print(json.dumps({"used": paid_used(), "cap": BUDGET, "reached": budget_reached()}, indent=2))
        return 0
    return run(args.task, args.condition, args.kind, args.retry_of, args.note, args.smoke)


if __name__ == "__main__":
    raise SystemExit(main())
