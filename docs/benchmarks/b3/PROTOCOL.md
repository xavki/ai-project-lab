# Benchmark B3 Protocol: Free-Cloud-First (Groq + Gemini Free) + Claude CLI Fallback

**Status:** RE-FROZEN on 2026-10-08 by the commit that sets this line, after attempt 1 (freeze `8b31de0`) was aborted by a harness defect and archived (`attempts/attempt1_8b31de0/`, excluded from the analysis; see `AUDIT.md`). 0/12 runs of this campaign at freeze. The harness records the exact commit and file hashes in `campaign.json`.  
**Benchmark ID:** B3  
**Date:** 2026-10-07  
**Seed:** 20261007  

---

## 1. Executive Summary & Experimental Question

The B3 benchmark evaluates whether a 2-model Free Cloud AI team (**Groq** `qwen/qwen3.8-27b` + **Gemini Free Tier** `gemini-3.8-flash`) can collaborate to solve software engineering tasks, maintaining quality comparable to **Claude CLI** while materially reducing the need to invoke Claude CLI.

* **Pre-Execution Amendment A1:** The Groq model was updated from `qwen-2.5-coder-32b` to `qwen/qwen3.8-27b` prior to campaign launch due to provider model deprecation/unavailability on Groq Cloud API. This amendment was formalized with **0/12 runs executed**. All tasks, hidden tests, prompts, decision rules, and architecture remain 100% unchanged.
* **Primary Research Question:** Can a 2-model free cloud team maintain software quality comparable to Claude CLI while avoiding a significant portion of paid/quota-restricted Claude CLI calls?
* **Finality Clause:** B3 is the FINAL architectural benchmark of `ai-project-lab`. **There will be NO B4.**

---

## 2. Experimental Arms and Architecture

### CONTROL Arm (Claude CLI Direct)
* **Model / Runner:** `claude-cli` (`claude` executable).
* **Flow:** Clean Initial Workspace $\rightarrow$ Task Prompt $\rightarrow$ Claude CLI execution $\rightarrow$ Visible Gate $\rightarrow$ Hidden Scorer.

### TREATMENT Arm (Free-Cloud-First + Claude CLI Fallback)
* **Developer:** Groq Cloud API (`qwen/qwen3.8-27b`, Amendment A1; originally `qwen-2.5-coder-32b`).
* **Reviewer:** Google AI Studio Free Tier (`gemini-3.8-flash`, standalone project with `BILLING_ENABLED = false`).
* **Flow:**
  1. Clean Initial Workspace $\rightarrow$ Developer generates `Patch A`.
  2. Reviewer inspects spec + `Patch A` + workspace $\rightarrow$ Reviewer generates `Corrected Patch B`.
  3. Apply `Patch B`.
  4. **Hidden Scorer Evaluation (Pre-Reset):** Evaluate `Patch B` with `test_hidden.py` to record Free Team quality offline (`free_visible_pass`, `free_hidden_requirement_pass_rate`, `free_hidden_full_pass`, `free_security_veto`).
  5. **Deterministic Visible Test Gate:** Run `test_visible.py`.
     * **If PASS:** Finalize run without invoking Claude CLI (`escalated_to_claude = false`).
     * **If FAIL:**
       - Hard reset workspace (`git reset --hard` + clean untracked files).
       - Invoke Claude CLI in Fallback Mode (`escalated_to_claude = true`).
       - **Fairness & Information Parity:** Claude CLI receives EXACTLY the same prompt and clean workspace as CONTROL. No pytest errors, no Free Team patches, no prior reasoning logs are passed to Claude CLI.

---

## 3. Strict Budget Caps & Zero-Paid Protections

1. **Gemini Paid API:** **0 calls permitted.** Hard failure if any paid Gemini endpoint is targeted.
2. **Groq API:** Free Tier only (`GROQ_API_KEY`).
3. **Gemini Free Reviewer:** Free Tier only without billing (`GEMINI_FREE_API_KEY`).
4. **Claude CLI Hard Cap:** Maximum absolute 12 invocations across the entire B3 campaign.

---

## 4. Free Tier Safety Check

Before any experimental run, the harness must verify:
* Groq `qwen/qwen3.8-27b` is responsive.
* Gemini Free `gemini-3.8-flash` is responsive.
* `GEMINI_FREE_API_KEY` is tied to an unbilled project (not readable through the API: the person running B3 confirms it explicitly with `--confirm-gemini-free-unbilled`; the harness also refuses a key equal to `GEMINI_API_KEY` / `GOOGLE_API_KEY`).
* Quotas are sufficient for 6 Treatment runs.
* Claude CLI is installed and responsive.

**If any Safety Check point fails, B3 is ABORTED IMMEDIATELY. No silent model substitution is permitted.**

---

## 5. Tasks & Matrix (N=12)

* **Tasks:** T1 through T6 (6 new tasks covering debugging, state sync, time windows, security, ORM migration, refactoring, concurrency).
* **Matrix:** 6 tasks $\times$ 2 arms = **12 scheduled runs** (6 CONTROL, 6 TREATMENT, seed 20261007).

---

## 6. Frozen Decision Rule (N=6 Paired Tasks)

### **STRONG GO**
* Final Treatment loses at most **1 of 6 tasks** vs CONTROL.
* Free Team resolves **$\ge 4 / 6$ tasks completely** without Claude escalation (`free_hidden_full_pass`).
* Claude CLI calls avoided $\ge 4 / 6$ ($66.7\%$).
* Operational reliability $\ge 90.0\%$.
* **0 vetoes** for security or regressions.

### **GO**
* Final Treatment loses at most **1 of 6 tasks** vs CONTROL.
* Free Team resolves **$\ge 3 / 6$ tasks completely** without Claude escalation (`free_hidden_full_pass`).
* Claude CLI calls avoided $\ge 3 / 6$ ($50.0\%$).
* Operational reliability $\ge 90.0\%$.
* **0 vetoes** for security or regressions.

### **NO-GO**
* Free Team resolves **$\le 1 / 6$ tasks completely** ($\text{Free-Only Full Pass} \le 1$).
* **OR** Claude CLI calls avoided $\le 1 / 6$ ($16.7\%$).
* **OR** $\ge 1$ severe security or regression veto.

### **UNCLEAR**
* Any other result not matching STRONG GO, GO, or NO-GO.

---

## 7. Architectural Selection Consequences

* **STRONG GO / GO:** Select **Free-Team + Claude Fallback** as the project's final architecture.
* **NO-GO:** Maintain **Claude Direct / Premium Simple** architecture.
* **UNCLEAR:** Document results and close research without launching any further benchmark.

---

## 8. Amendments (before any run)

### A1 (2026-10-07): Groq model `qwen-2.5-coder-32b` → `qwen/qwen3.8-27b`
* **Reason:** pre-execution provider deprecation/unavailability: `qwen-2.5-coder-32b` is no longer listed by
  `GET https://api.groq.com/openai/v1/models` (HTTP 200 with a valid `GROQ_API_KEY`).
* **When:** 0/12 runs. One technical probe of `qwen/qwen3.8-27b` (HTTP 200, `finish_reason stop`).
* **Scope:** only the Developer model. Nothing else changes because of A1.

### A2 (2026-10-07): pre-execution task validity amendment (authorized by the user)
* **Reason:** the pre-freeze audit found that the unmodified initial code of all six tasks already passed the visible
  gate, and that T4 and T5 had inconsistencies between the public specification and the scorer. That made the
  measurement of escalation, Claude calls avoided and Free Team success invalid.
* **When:** 0/12 runs. No B3 result has been observed, so this corrects experimental validity before the freeze and
  is not post-hoc tuning.
* **Changes:**
  - **Visible tests:** each task gets ONE new visible test, derived from the public requirement in `goal.md`. It is not
    a copy of a hidden case, and the initial (buggy) code fails it.
  - **Naive solutions:** each `naive/` becomes a plausible partial fix that passes all visible tests and fails at
    least one hidden test. This shows the hidden tests still measure behaviour the visible ones do not cover.
  - **T4 `goal.md`:** the `address` key is always present and is `None` when every address field is absent, `None`
    or an empty string. The old text ("or omitted") contradicted the hidden scorer and the reference.
  - **T5 `goal.md`:** the VIP 10% discount applies before tax to `item_cost - discount`; `net` is the price after
    both discounts and `discount_applied` is their sum. This is the semantics of the reference and the hidden tests;
    the original code comment said "pre-tax net cost".
  - **Unchanged:** hidden tests, reference solutions, hypothesis, arms, schedule, seed, budgets and decision rule.
  - **Validator:** now requires `initial visible FAIL`, `reference visible+hidden PASS`, `naive visible PASS` and
    `naive hidden FAIL` (`TASK_VALIDATION.json`).
* **Detail:** `AUDIT.md`, section "Amendment A2".

## 9. Implementation (audited 2026-10-07, `AUDIT.md`)

Fixed values in `scripts/b3_harness.py` and `scripts/b3_analyze.py`:

| Item | Value |
|---|---|
| Models | Groq `qwen/qwen3.8-27b`; Gemini Free `gemini-3.8-flash`; Claude CLI `--model claude-opus-5-5` |
| Prompts | `DEVELOPER_SYSTEM`, `REVIEWER_INSTRUCTION`, `developer_prompt()`, `reviewer_prompt()` in the harness. Claude (CONTROL and fallback) receives `goal.md` only |
| Developer/Reviewer input | `goal.md` + every file of the initial workspace (what Claude sees) + the target file name; Reviewer also gets Patch A |
| Claude CLI | `claude.exe` 2.1.283 by explicit path (`CLAUDE_EXE`, `CLAUDE_VERSION`); the safety check makes one real invocation with the frozen options. `--permission-mode acceptEdits --permission-prompts none`: reads and edits files inside its workspace and executes nothing (no commands, not even pytest), like the Free Team; no reads outside its workspace |
| Isolation | workspaces hold `project/` only; scoring copies the produced files into a separate directory per suite with the ORIGINAL visible or hidden tests, and runs pytest inside the Docker sandbox (`ai-lab-sandbox`, no network, only that directory mounted, no host environment) |
| Freeze identity | `campaign.json`, written before the first provider call: freeze commit, sha256 of every tracked file under the protocol, schedule, tasks, harness, analysis, `ai_lab/` and `docker/`, and the scoring image id. A restart under a different identity is refused |
| Budgets | Claude CLI ≤ 12 invocations, reserved durably before each one (`claude_invocations.jsonl`); Gemini Paid 0 calls; max 8192 output tokens per free call |
| Timeouts / retries | provider 180 s, one retry after 60 s on the same model; Claude CLI 900 s; pytest 120 s |
| Escalation | visible gate only, or no Patch B (a provider failed twice) |
| Claude CLI failure | recorded as an infrastructure failure, and the campaign stops (so a systematic failure cannot burn the Claude budget); a restart under the same freeze continues with the next run |
| Operational definitions | Free Team Full Pass, Claude avoided, task lost, reliability and vetoes: docstring of `scripts/b3_analyze.py` |
| Schedule / seed | `SCHEDULE.json` (fixed order), seed 20261007 |
