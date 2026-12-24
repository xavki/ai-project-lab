"""Task-level B2 bootstrap analysis and pre-registered decision rule.

Evaluates quality parity (hidden requirement pass rate) and paid Gemini call/token reduction.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path


def _percentile(values: list[float], fraction: float) -> float:
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def analyze_b2(scores: list[dict], *, seed=20261007, resamples=10000, margin=-0.05, call_reduction_target=0.40, token_reduction_target=0.40) -> dict:
    tasks = {}
    totals = {arm: {"gemini_calls": 0, "gemini_in_tokens": 0, "gemini_out_tokens": 0, "valid": 0, "runs": 0, "regressions": 0, "blocking_findings": 0}
              for arm in ("control", "treatment")}
              
    for score in scores:
        arm = score["arm"]
        if arm not in totals:
            raise ValueError(f"Unknown arm: {arm}")
        t_dict = tasks.setdefault(score["task"], {"control": [], "treatment": []})
        totals[arm]["runs"] += 1
        totals[arm]["gemini_calls"] += score.get("gemini_calls", 0)
        totals[arm]["gemini_in_tokens"] += score.get("gemini_in_tokens", 0)
        totals[arm]["gemini_out_tokens"] += score.get("gemini_out_tokens", 0)
        totals[arm]["regressions"] += score.get("regressions", 0)
        totals[arm]["blocking_findings"] += score.get("blocking_findings", 0)
        
        if score.get("valid", False):
            t_dict[arm].append(score["requirement_pass_rate"])
            totals[arm]["valid"] += 1
            
    per_task = {}
    deltas = []
    reasons = []
    
    for name, arms in sorted(tasks.items()):
        means = {arm: statistics.mean(values) if values else None for arm, values in arms.items()}
        delta = (means["treatment"] - means["control"]) if (means["treatment"] is not None and means["control"] is not None) else None
        per_task[name] = {**means, "delta": delta, "valid_reps": {arm: len(values) for arm, values in arms.items()}}
        if delta is None:
            reasons.append(f"{name}: missing valid arm reps")
        else:
            deltas.append(delta)
            
    complete = len(deltas) == len(tasks) and bool(tasks)
    D = statistics.mean(deltas) if deltas else None
    
    interval = None
    if deltas:
        rng = random.Random(seed)
        boot = sorted(statistics.mean(rng.choices(deltas, k=len(deltas))) for _ in range(resamples))
        interval = [_percentile(boot, 0.05), _percentile(boot, 0.95)]
        
    ctrl_calls = totals["control"]["gemini_calls"]
    treat_calls = totals["treatment"]["gemini_calls"]
    call_reduction = (ctrl_calls - treat_calls) / ctrl_calls if ctrl_calls > 0 else 0.0
    
    ctrl_in = totals["control"]["gemini_in_tokens"]
    treat_in = totals["treatment"]["gemini_in_tokens"]
    token_reduction = (ctrl_in - treat_in) / ctrl_in if ctrl_in > 0 else 0.0
    
    reliability = (totals["control"]["valid"] + totals["treatment"]["valid"]) / (totals["control"]["runs"] + totals["treatment"]["runs"]) if (totals["control"]["runs"] + totals["treatment"]["runs"]) > 0 else 0.0
    
    vetoes = [f"treatment has more {k}" for k in ("regressions", "blocking_findings") if totals["treatment"][k] > totals["control"][k]]
    
    decision = "UNCLEAR"
    
    # Enforce strict precedence order: NO-GO first, then GO, then UNCLEAR
    is_no_go = False
    if interval and interval[1] < margin:
        reasons.append("quality degradation exceeds allowed margin (-5 pp)")
        is_no_go = True
    if call_reduction < 0.25:
        reasons.append(f"insufficient paid call reduction ({call_reduction*100:.1f}% < 25%)")
        is_no_go = True
    if reliability < 0.85:
        reasons.append(f"operational reliability below 85% ({reliability*100:.1f}%)")
        is_no_go = True
    if vetoes:
        reasons.extend(vetoes)
        is_no_go = True

    if is_no_go:
        decision = "NO-GO"
    elif not complete:
        reasons.append("incomplete matrix")
        decision = "UNCLEAR"
    elif interval and interval[0] >= margin and call_reduction >= call_reduction_target and token_reduction >= token_reduction_target and reliability >= 0.95 and not vetoes:
        decision = "GO"
        reasons.append("quality degradation within margin and call/token reduction targets met")
    else:
        reasons.append("results fall in UNCLEAR region")
        decision = "UNCLEAR"
        
    return {
        "decision": decision,
        "D_quality_pp": round(D * 100, 2) if D is not None else None,
        "ci_90_pp": [round(interval[0] * 100, 2), round(interval[1] * 100, 2)] if interval else None,
        "paid_call_reduction_pct": round(call_reduction * 100, 2),
        "paid_token_reduction_pct": round(token_reduction * 100, 2),
        "reliability_pct": round(reliability * 100, 2),
        "reasons": reasons,
        "vetoes": vetoes,
        "per_task": per_task,
        "totals": totals,
        "complete": complete,
        "seed": seed,
        "resamples": resamples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger_file", type=Path)
    args = parser.parse_args()
    
    lines = [json.loads(line) for line in args.ledger_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [e for e in lines if e.get("type") == "run" and not e.get("pilot")]
    
    scores = []
    for r in runs:
        dev_calls = sum(1 for att in r.get("attempts", []) if att.get("provider") == "gemini")
        dev_in = sum(att.get("usage", {}).get("prompt_tokens", 0) for att in r.get("attempts", []) if att.get("provider") == "gemini" and isinstance(att.get("usage"), dict))
        regs = r.get("regressions", 0)
        reg_count = len(regs) if isinstance(regs, list) else int(regs)
        scores.append({
            "task": r["task"],
            "arm": r["arm"],
            "valid": r.get("classification") == "valid",
            "requirement_pass_rate": r.get("requirement_pass_rate", 0.0),
            "gemini_calls": dev_calls,
            "gemini_in_tokens": dev_in,
            "regressions": reg_count,
            "blocking_findings": r.get("blocking_findings", 0),
        })
        
    res = analyze_b2(scores)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
