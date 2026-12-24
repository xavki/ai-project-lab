"""Metrics computed from the structured logs and run history of a project.

Nothing is collected separately: every number here can be traced back to the
JSONL events in logs/ and the run files in state/history/.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .config import Settings

# Input includes prompt-cache reads/writes (Claude reports them separately from input_tokens).
TOKEN_KEYS = {"input": ("prompt_tokens", "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"),
              "output": ("completion_tokens", "output_tokens")}


def _events(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _tokens(usage: dict | None, kind: str) -> int:
    if not isinstance(usage, dict):
        return 0
    return sum(int(v) for k in TOKEN_KEYS[kind] if isinstance(v := usage.get(k), (int, float)))


def capability_metrics(events: list[dict]) -> dict:
    """Per auxiliary capability. estimated_context_tokens are chars/token ESTIMATES; provider_*_tokens are
    the real counts only when the provider reported them (never mixed)."""
    rows: dict[str, dict] = {}
    for e in events:
        if e.get("action") != "capability_call":
            continue
        row = rows.setdefault(e.get("capability") or "?", {
            "role": e.get("role"), "models": set(), "calls": 0, "ok": 0, "failures": 0, "timeouts": 0,
            "latency_seconds": 0.0, "estimated_context_tokens": 0, "input_size": 0, "output_size": 0,
            "provider_input_tokens": 0, "provider_output_tokens": 0, "provider_token_reports": 0,
            "estimated_tokens_removed": 0, "budget_trims": 0, "possible_truncations": 0,
            "availability": defaultdict(int)})
        row["calls"] += 1
        row["ok" if e.get("ok") else "failures"] += 1
        row["timeouts"] += e.get("result") == "timeout"
        row["latency_seconds"] += float(e.get("duration") or 0)
        row["estimated_context_tokens"] += int(e.get("estimated_context_tokens") or 0)
        row["estimated_tokens_removed"] += int(e.get("estimated_tokens_removed") or 0)
        row["budget_trims"] += bool(e.get("budget_trim"))
        row["possible_truncations"] += str(e.get("reason") or "").startswith("possible_context_truncation")
        row["input_size"] += int(e.get("input_size") or 0)
        row["output_size"] += int(e.get("output_size") or 0)
        if e.get("model"):
            row["models"].add(f"{e.get('provider')}/{e.get('model')}")
        if isinstance(e.get("provider_input_tokens"), int) or isinstance(e.get("provider_output_tokens"), int):
            row["provider_token_reports"] += 1
            row["provider_input_tokens"] += int(e.get("provider_input_tokens") or 0)
            row["provider_output_tokens"] += int(e.get("provider_output_tokens") or 0)
        row["availability"][e.get("result") or "none"] += 1
    for row in rows.values():
        row["models"] = sorted(row["models"])
        row["availability"] = dict(row["availability"])
        row["avg_latency_seconds"] = round(row["latency_seconds"] / row["calls"], 2) if row["calls"] else None
        row["latency_seconds"] = round(row["latency_seconds"], 2)
    return rows


def precheck_metrics(events: list[dict]) -> dict:
    """Security pre-scan outcome (H3): signals -> verified / candidates / rejected; candidates -> confirmed or
    rejected by the Reviewer. security_findings = verified signals + reviewer-confirmed candidates."""
    keys = ("security_signals", "verified_signals", "security_candidates", "rejected_signals")
    out = {k: 0 for k in keys}
    out.update(reviewer_confirmed_candidates=0, reviewer_rejected_candidates=0)
    for e in events:
        if e.get("action") == "security_precheck":
            for k in keys:
                out[k] += int(e.get(k) or 0)
        elif e.get("action") == "security_precheck_review":
            out["reviewer_confirmed_candidates"] += int(e.get("reviewer_confirmed_candidates") or 0)
            out["reviewer_rejected_candidates"] += int(e.get("reviewer_rejected_candidates") or 0)
    out["security_findings"] = out["verified_signals"] + out["reviewer_confirmed_candidates"]
    return {k: out[k] for k in (*keys[:1], "verified_signals", "security_candidates", "rejected_signals",
                                "security_findings", "reviewer_confirmed_candidates", "reviewer_rejected_candidates")}


def summary_metrics(events: list[dict]) -> dict:
    """ITERATION_SUMMARY (H4): model calls, failures (deterministic narrative used instead), narrative sentences
    discarded because they contradicted the deterministic state, and generation latency."""
    rows = [e for e in events if e.get("action") == "iteration_summary"]
    latency = sum(float(e.get("summary_generation_latency") or 0) for e in rows)
    return {"summaries": len(rows), "summary_calls": sum(int(e.get("summary_calls") or 0) for e in rows),
            "summary_failures": sum(int(e.get("summary_failures") or 0) for e in rows),
            "summary_contradictions": sum(int(e.get("summary_contradictions") or 0) for e in rows),
            "summary_generation_latency": round(latency / len(rows), 3) if rows else None}


RESEARCH_COUNTS = ("research_observations", "research_inferences", "research_unknowns",
                   "research_rejected_references", "research_verified_references")


def research_metrics(events: list[dict]) -> dict:
    """Research (H5): what reached the Developer as OBSERVED / INFERRED / UNKNOWN and what was rejected."""
    rows = [e for e in events if e.get("action") == "research_result"]
    return {"research_calls": len(rows), "research_failures": sum(1 for e in rows if e.get("result") is not True),
            **{k: sum(int(e.get(k) or 0) for e in rows) for k in RESEARCH_COUNTS}}


def compute(settings: Settings) -> dict:
    logs = settings.logs_dir
    providers: dict[str, dict] = defaultdict(lambda: {"calls": 0, "failures": 0, "seconds": 0.0, "fallback_calls": 0,
                                                      "input_tokens": 0, "output_tokens": 0, "roles": set(),
                                                      "errors": defaultdict(int)})
    for event in _events(logs / "agents.log"):
        key = f"{event.get('provider')}/{event.get('model') or 'default'}"
        row = providers[key]
        if event.get("action") == "provider_call":
            row["calls"] += 1
            row["seconds"] += float(event.get("duration") or 0)
            row["fallback_calls"] += 1 if event.get("fallback_index") else 0
            row["input_tokens"] += _tokens(event.get("usage"), "input")
            row["output_tokens"] += _tokens(event.get("usage"), "output")
            row["roles"].add(event.get("agent"))
        elif event.get("action") == "provider_failed":
            row["failures"] += 1
            row["errors"][event.get("result") or "error"] += 1
            row["roles"].add(event.get("agent"))
    provider_rows = []
    for key, row in sorted(providers.items(), key=lambda kv: -kv[1]["calls"]):
        attempts = row["calls"] + row["failures"]
        provider_rows.append({
            "provider": key, "roles": sorted(r for r in row["roles"] if r), "calls": row["calls"],
            "failures": row["failures"], "success_rate": round(row["calls"] / attempts, 3) if attempts else None,
            "avg_seconds": round(row["seconds"] / row["calls"], 1) if row["calls"] else None,
            "total_seconds": round(row["seconds"], 1), "fallback_calls": row["fallback_calls"],
            "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
            "errors": dict(row["errors"])})

    commands = _events(logs / "commands.log")
    command_stats = {
        "executed": sum(e.get("action") == "command_run" for e in commands),
        "failed": sum(e.get("action") == "command_run" and e.get("result") not in (0, None) for e in commands),
        "denied": sum(e.get("action") == "command_denied" for e in commands),
        "asked": sum(e.get("action") == "command_ask" for e in commands),
        "via_rtk": sum(bool(e.get("rtk")) for e in commands),
    }

    runs, phases, first_pass, iterations, security_blocks, security_discarded = [], 0, 0, 0, 0, 0
    history = settings.state_dir / "history"
    for path in sorted(history.glob("run_*.json")) if history.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        done = [p for p in (data.get("roadmap") or {}).get("phases", []) if p.get("status") == "completed"]
        phases += len(done)
        first_pass += sum(p.get("iterations") == 1 for p in done)
        iterations += sum(int(p.get("iterations") or 0) for p in done)
        for it in data.get("iterations", []):
            sec = it.get("security") or {}
            security_blocks += int(sec.get("blocking") or 0)
            security_discarded += int(sec.get("discarded") or 0)
        runs.append({"run_id": data.get("run_id"), "status": data.get("status"), "iterations": data.get("iteration"),
                     "phases_done": len(done), "phases": len((data.get("roadmap") or {}).get("phases", []))})
    finished = [r for r in runs if r["status"] in ("completed", "failed", "error", "stopped")]
    return {
        "project": settings.project,
        "runs": {"total": len(runs), "completed": sum(r["status"] == "completed" for r in runs),
                 "success_rate": round(sum(r["status"] == "completed" for r in finished) / len(finished), 3)
                 if finished else None, "recent": runs[-10:][::-1]},
        "phases": {"completed": phases, "first_pass_approved": first_pass,
                   "first_pass_rate": round(first_pass / phases, 3) if phases else None,
                   "avg_iterations_per_phase": round(iterations / phases, 2) if phases else None},
        "providers": provider_rows,
        "commands": command_stats,
        "security": {"blocking_findings": security_blocks, "unproven_discarded": security_discarded},
        "capabilities": capability_metrics(_events(logs / "agents.log")),
        "security_precheck": precheck_metrics(_events(logs / "review.log")),
        "summary": summary_metrics(_events(logs / "agents.log")),
        "research": research_metrics(_events(logs / "agents.log")),
    }
