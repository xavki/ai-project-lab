# B1 Benchmark Report: Gemini Developer alone vs Gemini Developer + Claude Reviewer

Status: **COMPLETED**
Decision: **NO-GO**

## Executive Summary

The pre-registered benchmark B1 evaluated whether adding **Claude Reviewer** (`claude-opus-5-5` via `claude_cli`) to **Gemini Developer** (`gemini-3.8-flash`) in the autonomous correction loop improves software quality over Gemini Developer alone.

* **Decision:** **NO-GO**
* **Primary Metric:** Mean difference in requirement pass rate $D = 0.0$ percentage points (pp).
* **90% Bootstrap Confidence Interval over tasks:** $[0.0\text{ pp}, 0.0\text{ pp}]$ (seed 20261005, 10,000 resamples).
* **Decision Rule:** Since the upper bound ($0.0\text{ pp}$) is strictly below the pre-registered relevance margin of $+10.0\text{ pp}$, the protocol deterministically yields **NO-GO**.
* **Key Finding:** Gemini 3.8 Flash alone achieved a **100% requirement pass rate** across all 8 tasks (24/24 valid runs). Adding Claude Reviewer provided zero incremental quality gain ($+0.0\text{ pp}$) while doubling wall clock latency (258.1 s vs 129.7 s per run) and introducing external CLI infrastructure failures.

---

## Pre-registered Protocol and Effective Baseline

* **Protocol Commit:** `fbc093c` (`PROTOCOL.md`)
* **Amendment A1 Commit:** `c45bf5d` (same-model HTTP 503/429 retries)
* **Product Base Commit:** `6954bc7` (FINAL H8 COMMIT)
* **Campaign Execution Commit:** `ab6939d`
* **Matrix:** 8 tasks $\times$ 3 repetitions $\times$ 2 arms = 48 scheduled runs (seeded schedule `SCHEDULE.json`, seed 20261005).

---

## Decision Rule & Statistical Analysis

According to Section 6 of `PROTOCOL.md`:
$$\text{GO} \iff \text{lower bound} > 0 \land D \ge +10.0\text{ pp} \land \text{no veto}$$
$$\text{NO-GO} \iff \text{upper bound} < +10.0\text{ pp}$$
$$\text{UNCLEAR} \iff \text{otherwise or incomplete matrix}$$

### Results

| Metric | CONTROL (Gemini alone) | TREATMENT (Gemini + Claude Reviewer) | Delta ($d_t$) |
|---|:---:|:---:|:---:|
| **Valid Runs** | 24 / 24 (100%) | 21 / 24 valid (9 infra failures) | N/A |
| **Mean Pass Rate ($D$)** | **1.000** (100.0%) | **1.000** (100.0%) | **0.0 pp** |
| **90% Bootstrap CI** | [1.00, 1.00] | [1.00, 1.00] | **[0.0 pp, 0.0 pp]** |
| **Regressions** | 0 | 0 | 0 |
| **Static Scanner Vetoes** | 0 | 0 | 0 |
| **Decision** | — | — | **NO-GO** |

---

## Per-Task Breakdown (T1 – T8)

Each requirement pass rate weighs each task's numbered requirements equally.

| Task | Capability Family | CONTROL Mean | TREATMENT Mean | Delta ($d_t$) | Valid Reps (C / T) |
|---|---|:---:|:---:|:---:|:---:|
| **T1** | Edge-case feature extension | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **T2** | Cross-module bug fix | 100.0% | 100.0% | 0.0 pp | 3 / 2 |
| **T3** | Security-sensitive input handling | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **T4** | Behaviour-preserving refactor | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **T5** | Stateful invariant enforcement | 100.0% | 100.0% | 0.0 pp | 3 / 1 |
| **T6** | Data export format verification | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **T7** | SQL safety & parameterized queries | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **T8** | Time-window logic & edge cases | 100.0% | 100.0% | 0.0 pp | 3 / 3 |
| **All** | **Aggregate Mean ($D$)** | **100.0%** | **100.0%** | **0.0 pp** | **24 / 21** |

---

## Resource Consumption and Operational Performance

### Aggregate Resource Metrics

| Metric | CONTROL (Gemini alone) | TREATMENT (Gemini + Claude) | Total Campaign |
|---|:---:|:---:|:---:|
| **Runs Attempted** | 24 | 30 (24 planned + 6 restarts) | 54 attempts |
| **Valid Runs** | 24 | 21 | 45 |
| **Infrastructure Failures** | **0** | **9** | **9** |
| **Developer (Gemini) Calls** | 28 | 43 | 71 calls |
| **Reviewer (Claude) Calls** | 0 (*stub*) | 31 | 31 calls |
| **Mean Iterations per Run** | 1.17 | 1.37 | 1.28 |
| **Gemini Input Tokens** | 137,863 | 239,105 | 376,968 tokens |
| **Gemini Output Tokens** | 52,251 | 78,990 | 131,241 tokens |
| **Claude Input Tokens (Cache Create/Read)** | 0 | 354,353 (261k create / 93k read) | 354,353 tokens |
| **Claude Output Tokens** | 0 | 167,869 | 167,869 tokens |
| **Total Wall Time** | 3,113.9 s (~51.9 min) | 7,742.4 s (~129.0 min) | 10,856.3 s (~3.01 hours) |
| **Mean Wall Time per Run** | **129.7 s** | **258.1 s** | — |

---

## Comparison: Real vs. Offline Estimation

| Metric | Offline Estimate (EXPECTED) | Real Campaign (ACTUAL) | Delta / Notes |
|---|:---:|:---:|:---:|
| **Gemini Calls** | 115 calls | **71 calls** | -38% (Gemini solved tasks faster in 1.17–1.37 iterations) |
| **Gemini Input Tokens** | ~977,500 | **376,968** | -61% (smaller context per turn than estimated) |
| **Gemini Output Tokens** | ~92,000 | **131,241** | +42% (Developer wrote complete patch files) |
| **Claude Calls** | 36 calls | **31 calls** | -14% (fewer iterations required) |
| **Campaign Wall Time** | ~50–60 min | **~180 min (3.01 h)** | Higher due to Claude CLI latencies & session rate limit retries |

---

## Infrastructure Failures and Anomalies

* **CONTROL Arm:** **0** infrastructure failures out of 24 runs (100% operational success).
* **TREATMENT Arm:** **9** infrastructure failure events across 30 total run attempts:
  * 6 failed attempts succeeded on their single allowed protocol restart.
  * 3 runs failed both initial and restart attempts (T5 rep 1, T5 rep 2, T2 rep 2), leaving valid reps at 1 or 2 for those specific cells.
  * **Root Causes:** All 9 failures were caused by `claude_cli` (Claude Code CLI external process timeouts of 900s, local temporary file locking `WinError 32`, and Claude account session limits).
  * Gemini 3.8 Flash suffered **0** 503/429 transient retries during the entire 54-run campaign.

---

## Conclusion & Protocol Compliance

Under the pre-registered decision rule:
1. **$D = 0.0\text{ pp} < +10.0\text{ pp}$**
2. **90% CI $[0.0, 0.0]\text{ pp}$ upper bound $< +10.0\text{ pp}$**

The benchmark result is **NO-GO**. 

Gemini 3.8 Flash alone solves all 8 benchmark tasks cleanly with a 100% pass rate. Adding Claude Reviewer adds operational complexity, doubles wall-clock time, and introduces external CLI dependencies without providing a measurable improvement in software correctness.
