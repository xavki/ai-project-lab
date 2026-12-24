"""Unit tests for B2 benchmark harness and hidden test security isolation."""

import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from b2_benchmark import make_schedule, TASK_IDS, ARMS, REPS, SEED
from b2_analyze import analyze_b2


def test_b2_schedule_structure():
    sched = make_schedule()
    assert len(sched) == 24  # 6 tasks x 2 reps x 2 arms
    tasks_count = {t: 0 for t in TASK_IDS}
    arms_count = {a: 0 for a in ARMS}
    
    for item in sched:
        tasks_count[item["task"]] += 1
        arms_count[item["arm"]] += 1
        
    for t in TASK_IDS:
        assert tasks_count[t] == 4  # 2 reps x 2 arms
    for a in ARMS:
        assert arms_count[a] == 12  # 6 tasks x 2 reps


def test_b2_hidden_test_security_isolation():
    b2_tasks = REPO / "docs" / "benchmarks" / "b2" / "tasks"
    for tid in TASK_IDS:
        proj_dir = b2_tasks / tid / "project"
        hidden_in_proj = list(proj_dir.glob("**/hidden*")) + list(proj_dir.glob("**/test_R*"))
        assert not hidden_in_proj, f"Hidden test leakage in agent workspace for {tid}: {hidden_in_proj}"


def test_b2_decision_rule_go():
    scores = []
    for t in TASK_IDS:
        # Control: 2 reps, 100% pass rate, 2 calls/run, 10k tokens
        scores.append({"task": t, "arm": "control", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 2, "gemini_in_tokens": 10000})
        scores.append({"task": t, "arm": "control", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 2, "gemini_in_tokens": 10000})
        # Treatment: 2 reps, 100% pass rate, 1 call/run (50% call & token reduction)
        scores.append({"task": t, "arm": "treatment", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 1, "gemini_in_tokens": 5000})
        scores.append({"task": t, "arm": "treatment", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 1, "gemini_in_tokens": 5000})
        
    res = analyze_b2(scores)
    assert res["decision"] == "GO"
    assert res["paid_call_reduction_pct"] == 50.0
    assert res["paid_token_reduction_pct"] == 50.0
    assert res["D_quality_pp"] == 0.0


def test_b2_decision_rule_no_go_degradation():
    scores = []
    for t in TASK_IDS:
        scores.append({"task": t, "arm": "control", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 2})
        scores.append({"task": t, "arm": "control", "valid": True, "requirement_pass_rate": 1.0, "gemini_calls": 2})
        # Treatment degrades to 80% pass rate (-20 pp)
        scores.append({"task": t, "arm": "treatment", "valid": True, "requirement_pass_rate": 0.8, "gemini_calls": 1})
        scores.append({"task": t, "arm": "treatment", "valid": True, "requirement_pass_rate": 0.8, "gemini_calls": 1})
        
    res = analyze_b2(scores)
    assert res["decision"] == "NO-GO"
