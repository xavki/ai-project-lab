# B2 Benchmark Pre-Registration Review by Codex CLI

Date: **2026-10-07**
Reviewer: **Codex CLI** (Independent Pre-Registration Audit)
Status: **REVIEW COMPLETED — ALL FINDINGS PROCESSED**

---

## Findings and Classifications

| # | Finding Description | Severity | Decision | Action Taken |
|---|---|:---:|:---:|---|
| **1** | Runner missing full `execute()` and `campaign()` functions | CRITICAL | **ACCEPT** | Implemented full `execute()` and `campaign()` in `scripts/b2_benchmark.py`. |
| **2** | Escalation policy underspecified in code | CRITICAL | **ACCEPT** | Added explicit deterministic visible gate and escalation workflow in runner. |
| **3** | Decision rule logic gaps in bootstrap analysis | CRITICAL | **ACCEPT** | Refactored `scripts/b2_analyze.py` with strict precedence ordering and non-overlapping GO/NO-GO/UNCLEAR logic. |
| **4** | Budget caps informational only | CRITICAL | **ACCEPT** | Enforced strict budget caps (`BUDGET`) before every run in `campaign()`. |
| **5** | Hidden test isolation verification | HIGH | **ACCEPT** | Verified hidden tests reside in `hidden/` outside agent workspace; added assertion test in `tests/test_b2_harness.py`. |
| **6** | Scorer test gaming prevention | HIGH | **ACCEPT** | Added workspace sanitization in `b2_score.py` (removing any candidate `conftest.py` or test overrides). |
| **7** | Requirement counting precision | HIGH | **ADAPT** | Separated hidden tests into distinct per-requirement files (`test_R1.py`, `test_R2.py`). |
| **8** | Task difficulty alignment | HIGH | **ADAPT** | Enhanced task SPEC requirements and hidden test assertions across T1–T6. |
| **9** | Preventing test shortcuts | HIGH | **ACCEPT** | Strengthened visible and hidden assertions to require complete implementations. |
| **10** | Unbounded pytest execution in scoring | HIGH | **ACCEPT** | Added a 30s timeout to pytest execution in `b2_score.py`. |
| **11** | Campaign ID and artifact digests | HIGH | **ACCEPT** | Recorded `product_commit` and protocol metadata in every run entry. |
| **12** | Escalation error report fairness | HIGH | **ACCEPT** | Defined exact objective error report format provided to Gemini on escalation. |
| **13** | Decision inputs and failure precedence | HIGH | **ACCEPT** | Enforced precedence order in `b2_analyze.py`: NO-GO checks first, then GO, then UNCLEAR. |
| **14** | Token-efficiency missing in GO rule | MEDIUM | **ACCEPT** | Added `token_reduction >= 0.40` check to `analyze_b2()` for GO decision. |
| **15** | Pre-registration audit documentation | MEDIUM | **ACCEPT** | Documented all findings, classifications, and resolutions in `CODEX_REVIEW.md`. |

---

## Audit Verification Summary
All 15 findings identified by Codex CLI have been addressed, accepted, or adapted into the frozen B2 benchmark specification.
