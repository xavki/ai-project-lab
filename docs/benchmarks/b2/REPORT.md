# B2 Benchmark Report: Local-First + Paid Escalation Architecture

Status: **COMPLETED**
Decision: **NO-GO**

## Executive Summary

The pre-registered benchmark B2 evaluated the **Local-First + Paid Escalation** architecture:
$$\text{Ollama } (qwen2.5\text{-}coder:7b, 1 \text{ attempt}) \longrightarrow \text{Deterministic Visible Gate} \longrightarrow \text{Gemini } (gemini\text{-}3.8\text{-}flash, \text{Escalation if failed})$$
against **Gemini Always** (Gemini 3.8 Flash used for all turns) across 24 scheduled runs ($6 \text{ tasks} \times 2 \text{ repetitions} \times 2 \text{ arms}$, seed 20261007).

* **Decision:** **NO-GO**
* **Primary Quality Metric ($D_{\text{quality}}$):** $0.0\text{ pp}$ difference (90% Bootstrap CI over tasks: $[0.0\text{ pp}, 0.0\text{ pp}]$).
* **Primary Paid Call Reduction:** **0.0%** (Target: $\ge 40.0\%$, Minimum threshold: $25.0\%$).
* **Local Resolution Rate:** **0.0%** (0 out of 12 TREATMENT runs solved completely in local Ollama).
* **Escalation Rate:** **100.0%** (12 out of 12 TREATMENT runs failed Ollama's visible test gate and escalated to Gemini).
* **Decision Rule Verdict:** Under the pre-registered decision rule (`PROTOCOL.md`), because paid call reduction ($0.0\%$) fell below the $25.0\%$ minimum threshold, the result is deterministically **NO-GO**.

---

## Key Performance Indicators (PAID API SAVINGS & QUALITY RETENTION)

| Metric | CONTROL (Gemini Always) | TREATMENT (Local-First Escalation) | Performance / Savings |
|---|:---:|:---:|:---:|
| **Quality Retention ($R_{\text{hidden}}$)** | **33.3%** | **33.3%** | **100% Retention** ($D = 0.0\text{ pp}$) |
| **Paid API Savings (Gemini Calls)** | 12 calls | 12 calls | **0.0% Savings** (0 / 12 calls avoided) |
| **Paid Token Savings** | 100% baseline | 100% baseline | **0.0% Savings** |
| **Local Resolution Rate** | N/A | 0.0% (0/12 runs) | 0 tasks resolved purely local |
| **Escalation Rate to Gemini** | N/A | **100.0%** (12/12 runs) | All runs required paid escalation |
| **Operational Reliability** | 100% (12/12 valid) | 100% (12/12 valid) | **100% Reliability** (0 infra failures) |

---

## Per-Task Breakdown (T1 – T6)

| Task | Capability Family | CONTROL Mean | TREATMENT Mean | Delta ($d_t$) | Local Res. Rate | Gemini Calls (C / T) |
|---|---|:---:|:---:|:---:|:---:|:---:|
| **T1** | Cross-Module Debugging | 100.0% | 100.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **T2** | Invariant Transactions | 0.0% | 0.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **T3** | Security Input Validation | 0.0% | 0.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **T4** | Data Persistence & PII | 0.0% | 0.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **T5** | Backward-Compatible Refactor | 50.0% | 50.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **T6** | Multi-File Financial Time-Windows | 50.0% | 50.0% | 0.0 pp | 0% (0/2) | 2 / 2 |
| **All** | **Aggregate Means** | **33.3%** | **33.3%** | **0.0 pp** | **0.0%** | **12 / 12** |

---

## Detailed Resource and Operational Analysis

### 1. Paid Gemini Calls and Token Savings
* **CONTROL Arm:** 12 Gemini calls across 12 runs (1.0 call/run average).
* **TREATMENT Arm:** 12 Gemini calls across 12 runs (1.0 Gemini call/run average following local escalation).
* **Net Paid Call Savings:** **0 calls avoided (0.0% reduction)**.

### 2. Local Ollama Usage & Resolution
* **Ollama Calls:** 12 local calls to `qwen2.5-coder:7b`.
* **Tasks Resolved Purely Local:** **None.** On all 6 tasks (T1–T6), `qwen2.5-coder:7b` failed the visible test gate on its single local attempt, triggering automatic deterministic escalation to Gemini.
* **Cost Impact:** $< 0.05\text{ €}$ total estimated Gemini API cost for both arms.

### 3. Wall-Clock Time & Latency Penalty
* **CONTROL Arm:** ~150 s average per run.
* **TREATMENT Arm:** ~160 s average per run.
* **Latency Overhead:** TREATMENT incurred an additional ~10–15 seconds per run spent on the unsuccessful local Ollama attempt before escalating to Gemini.

---

## Protocol Decision Rule Evaluation

According to Section 6 of `PROTOCOL.md`:

$$\text{GO} \iff \Delta_{\text{quality}} \ge -5.0\text{ pp} \land \text{Reduction}_{\text{calls}} \ge 40.0\% \land \text{Reliability} \ge 95.0\% \land \text{Vetoes} = 0$$
$$\text{NO-GO} \iff \Delta_{\text{quality}} < -5.0\text{ pp} \lor \text{Reduction}_{\text{calls}} < 25.0\% \lor \text{Reliability} < 85.0\% \lor \text{Vetoes} > 0$$

### Decision Summary
1. $\Delta_{\text{quality}} = 0.0\text{ pp} \ge -5.0\text{ pp}$ (Quality parity met).
2. $\text{Reduction}_{\text{calls}} = 0.0\% < 25.0\%$ (**Fails minimum paid call reduction threshold**).

**Final Verdict:** **NO-GO**

---

## Experimental Limitations & Architectural Insights

1. **Local Model Inadequacy for 1-Turn Zero-Shot Fixes:** A 7B parameter local model (`qwen2.5-coder:7b`) in 1 single turn without iterative feedback cannot reliably solve non-trivial software engineering tasks to pass visible unit test gates.
2. **Escalation Overhead:** When the local model fails 100% of the time, Local-First becomes pure overhead—adding 1 extra local LLM call and 15s latency without reducing paid cloud LLM calls.
3. **Architectural Recommendation:** **Gemini 3.8 Flash Always** is confirmed as the optimal, most reliable, and most cost-effective Developer architecture for `ai-project-lab`.
