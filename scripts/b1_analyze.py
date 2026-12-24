"""Task-level B1 bootstrap analysis and pre-registered decision rule."""

import argparse
import json
import random
import statistics
from pathlib import Path


def _percentile(values, fraction):
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def analyze(scores: list[dict], *, seed=20261005, resamples=10000, margin=0.10) -> dict:
    if resamples < 1:
        raise ValueError("resamples must be positive")
    tasks = {}
    totals = {arm: {"regressions": 0, "blocking_findings": 0, "valid": 0, "runs": 0}
              for arm in ("control", "treatment")}
    for score in scores:
        arm = score["arm"]
        if arm not in totals:
            raise ValueError(f"unknown arm: {arm}")
        task = tasks.setdefault(score["task"], {"control": [], "treatment": []})
        totals[arm]["runs"] += 1
        for key in ("regressions", "blocking_findings"):
            totals[arm][key] += score[key]
        if score["valid"]:
            task[arm].append(score["requirement_pass_rate"])
            totals[arm]["valid"] += 1
    per_task = {}
    deltas = []
    reasons = []
    for name, arms in sorted(tasks.items()):
        means = {arm: statistics.mean(values) if values else None
                 for arm, values in arms.items()}
        delta = (means["treatment"] - means["control"]
                 if all(value is not None for value in means.values()) else None)
        per_task[name] = {**means, "delta": delta,
                          "valid_reps": {arm: len(values) for arm, values in arms.items()}}
        if delta is None:
            reasons.append(f"{name}: missing valid arm")
        else:
            deltas.append(delta)
    complete = bool(tasks) and len(deltas) == len(tasks)
    D = statistics.mean(deltas) if deltas else None
    interval = None
    if deltas:
        rng = random.Random(seed)
        boot = sorted(statistics.mean(rng.choices(deltas, k=len(deltas)))
                      for _ in range(resamples))
        interval = [_percentile(boot, .05), _percentile(boot, .95)]
    vetoes = [f"treatment has more {key}" for key in ("regressions", "blocking_findings")
              if totals["treatment"][key] > totals["control"][key]]
    decision = "UNCLEAR"
    if not complete:
        reasons.append("incomplete matrix")
    elif interval[0] > 0 and D >= margin:
        if vetoes:
            reasons.extend(vetoes)
        else:
            decision = "GO"
            reasons.append("positive lower bound and mean meets relevance margin")
    elif interval[1] < margin:
        decision = "NO-GO"
        reasons.append("upper bound below relevance margin")
    else:
        reasons.append("interval and mean do not satisfy GO or NO-GO")
    return {"per_task": per_task, "D": D, "interval": interval,
            "decision": decision, "reasons": reasons, "vetoes": vetoes,
            "complete": complete, "totals": totals,
            "seed": seed, "resamples": resamples, "margin": margin}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(json.loads(args.scores.read_text(encoding="utf-8"))), indent=2))


if __name__ == "__main__":
    main()
