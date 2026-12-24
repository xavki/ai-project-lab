# B2 — Local-First + Paid Escalation Benchmark Protocol (pre-registered)

Status: **FROZEN before any counted run.** 

## 1. Question and Hypotheses
Question: Can a **Local-First + Paid Escalation** architecture (Ollama local developer -> deterministic visible gate -> Gemini 3.8 Flash escalation on failure) maintain software quality comparable to **Gemini Always** (quality degradation $\le 5.0$ percentage points) while materially reducing paid Gemini API calls ($\ge 40\%$ call reduction) and tokens?

- H1 (Quality Parity): TREATMENT achieves a hidden requirement pass rate within 5.0 pp of CONTROL.
- H2 (Cost & Token Efficiency): TREATMENT reduces paid Gemini API calls and input/output tokens by at least 40% compared to CONTROL.

---

## 2. Arms (identical except escalation workflow)

| Aspect | CONTROL (Gemini Always) | TREATMENT (Local-First + Escalation) |
|---|---|---|
| Initial Developer | `gemini:gemini-3.8-flash`, no fallback | `ollama:qwen2.5-coder:7b` (local host, 0€ cost) |
| Initial Attempts | Up to 3 iterations with Gemini | **Exactly 1 attempt** with Ollama |
| Visible Gate | `pytest` visible + `ruff`/`mypy` + static scanner | Same |
| Escalation Trigger | N/A (Always Gemini) | Escalates immediately if Ollama attempt fails visible gate |
| Escalated Developer | N/A | `gemini:gemini-3.8-flash` (up to 2 iterations) |
| Workspace on Escalation | N/A | **Restored to clean initial workspace** (Ollama's code discarded) |
| Context on Escalation | N/A | Receives `goal.md` + `SPEC.md` + **objective error report** of local failure |
| Reviewer | Neutral stub (0 LLM calls) | Neutral stub (0 LLM calls) |
| Security Gate | Deterministic static checks (`SECURITY_REVIEW=phase`) | Same |
| Ollama / Research | Off (asserted) | Off (asserted, only developer role uses Ollama) |
| Max Total Iterations | 3 iterations | 1 local attempt + max 2 escalated iterations = 3 max |

---

## 3. Tasks (6, fixed and validated before freezing)

Each task directory `docs/benchmarks/b2/tasks/Tn/` contains:
- `project/` — starting repository copied into a fresh temporary workspace (`SPEC.md`, visible tests).
- `SPEC.md` — numbered requirements `R1..Rk`.
- `hidden/` — hidden acceptance tests (`test_Rk_*`), isolated from the agent's workspace.
- `reference/` — complete reference solution (passes visible and hidden tests).
- `naive/` — solution passing visible tests but failing at least one hidden requirement.

### Task Family Coverage
* **B2-T1 (Cross-Module Debugging):** State propagation bug across session, cache, and audit modules.
* **B2-T2 (Invariant Transactions):** Partial rollback in multi-item order allocation.
* **B2-T3 (Security Input Validation):** Hierarchical JSON sanitizer against prototype pollution and depth attacks.
* **B2-T4 (Data Persistence & PII Encryption):** User schema migration pipeline with AES-GCM field encryption.
* **B2-T5 (Backward-Compatible Refactor):** Asynchronous observer notification engine wrapping legacy synchronous APIs.
* **B2-T6 (Multi-File Financial Time-Windows):** Multi-currency tax and discount calculator across overlapping timezone bounds.

---

## 4. Runs and Seeded Schedule
- 6 tasks $\times$ 2 arms $\times$ 2 repetitions = **24 scheduled runs**.
- Seeded random ordering using seed **20261007** (`random.Random(20261007)`).
- Fresh temporary workspace per run (isolated outside `workspace/`).

---

## 5. Scoring and Metrics

### Primary Metrics
1. **Quality Metric ($R_{\text{hidden}}$):** Requirement pass rate on hidden acceptance tests (0.0 to 1.0).
   $$D_{\text{quality}} = \text{Mean}(R_{\text{hidden, TREATMENT}}) - \text{Mean}(R_{\text{hidden, CONTROL}}) \quad (\text{percentage points})$$
2. **Paid Usage Metric ($\text{Reduction}_{\text{calls}}$):** Percentage reduction in paid Gemini API calls:
   $$\text{Reduction}_{\text{calls}} = \frac{\text{Calls}_{\text{CONTROL}} - \text{Calls}_{\text{TREATMENT}}}{\text{Calls}_{\text{CONTROL}}} \times 100\%$$

### Secondary Metrics
- Gemini Input/Output tokens, Ollama calls and inference time, wall-clock time, escalation rate, infrastructure failures, patch size, static linter warnings.

---

## 6. Decision Rule (Frozen)

Evaluation uses 10,000 bootstrap resamples over tasks (seed 20261007) for 90% percentile confidence interval $[CI_{\text{lower}}, CI_{\text{upper}}]$ of $D_{\text{quality}}$.

### **GO (Adopt Local-First + Paid Escalation)**
$$\text{GO} \iff \begin{cases}
CI_{\text{lower}} \ge -5.0\text{ pp} \\
\text{Reduction}_{\text{calls}} \ge 40.0\% \\
\text{Operational Reliability} \ge 95.0\% \\
\text{Vetoes} = 0
\end{cases}$$

### **NO-GO (Reject Architecture)**
$$\text{NO-GO} \iff \begin{cases}
CI_{\text{upper}} < -5.0\text{ pp} \quad \lor \\
\text{Reduction}_{\text{calls}} < 25.0\% \quad \lor \\
\text{Operational Reliability} < 85.0\% \quad \lor \\
\text{Vetoes} > 0
\end{cases}$$

### **UNCLEAR**
$$\text{UNCLEAR} \iff \text{Any outcome not satisfying all conditions of GO or NO-GO}$$

*Vetoes:* TREATMENT has more static blocking findings or regressions on visible tests than CONTROL.

---

## 7. Budget Cap & Safety Constraints
- **Gemini Input Tokens Cap:** $\le 1,000,000$ tokens.
- **Gemini Paid Calls Cap:** $\le 40$ calls.
- Exceeding any budget cap immediately stops the campaign (`STOP: budget limit reached`) and yields `UNCLEAR` due to an incomplete matrix.

---

## 8. Amendments
*None.*
