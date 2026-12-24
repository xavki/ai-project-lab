# B1 — Does Claude Reviewer improve Gemini Developer? (pre-registered protocol)

Status: **FROZEN before any run.** The commit that adds this file (plus tasks, hidden tests and runner) is recorded in
every run's evidence. Criteria are not changed after seeing results. Changes before the first counted run are listed
in "Amendments" with their reason. Draft reviewed independently by Codex CLI (read-only); its 12 findings and how each
was handled are in `CODEX_REVIEW.md`.

Product base: `FINAL H8 COMMIT 6954bc7` (plus the B1 harness commits).

## 1. Question and hypotheses
Question: does the **current pipeline** — Gemini Developer -> Claude Reviewer -> normal correction loop — produce
better software than **Gemini Developer alone** with the same test-driven correction loop, and at what cost?

- This compares the practical pipeline: the extra Developer turns caused by review feedback are part of the
  treatment. B1 does **not** separate "Claude's judgement" from "more turns"; that needs a budget-matched Gemini
  self-review arm (a follow-up experiment, run only if B1 is GO or UNCLEAR).
- H1: TREATMENT has a higher requirement pass rate on hidden acceptance checks than CONTROL.
- Relevance margin: **+10 percentage points** of requirement pass rate.

## 2. Arms (identical except the reviewer)
| | CONTROL (Gemini-only) | TREATMENT (Gemini + Claude) |
|---|---|---|
| Developer | `gemini:gemini-3.8-flash`, **no fallback** | same |
| Reviewer | neutral stub: approves, empty summary/issues/criteria, never calls a model; recorded `review_performed=false` | `claude_cli --model claude-opus-5-5`, no fallback |
| Correction loop | test failures + deterministic security findings fed back | same + review feedback |
| Planner | off (`--no-plan`, single phase) | same |
| Security gate | `SECURITY_REVIEW=phase`, **AI security agent off** (no `SECURITY_PROVIDER`), deterministic sources (static, secrets, dependency audit with `NETWORK_ENABLED=false`) | same |
| Ollama capabilities | all off (asserted) | same |
| EvaluationEngine | shadow: `EVALUATION_ENGINE_ENABLED=false` (asserted) | same |
| Iterations | `MAX_PHASE_RETRIES=3`, `MAX_ITERATIONS=4` | same |
| Invalid replies | `DEVELOPER_INVALID_RETRIES=1` | same |
| Context | `CONTEXT_MODE=legacy`, `PATCH_EDITING_ENABLED` as frozen in the effective config | same |
| Seeded replies | none (asserted zero) | same |

The effective configuration of every run (all settings after overrides, secrets excluded) is saved with the run; a
run whose effective configuration differs from the frozen one (other than the arm-specific reviewer) is invalid.

Control stub honesty: it produces `approved=True` with empty `summary`, `issues`, `criteria`, `missing_tests`; its
review is never counted as verified requirements (the scoring below does not use review results at all).

## 3. Tasks (8, fixed before any run)
Each task directory `tasks/Tn/` contains:
- `project/` — the starting repository copied into a fresh temporary workspace (includes `SPEC.md` and the visible
  tests). The goal given to the pipeline is `goal.md` (which points to `SPEC.md`).
- `SPEC.md` — numbered requirements `R1..Rk`; every behaviour checked by a hidden test is stated in a requirement.
- `hidden/` — acceptance tests, one or more per requirement, named `test_Rk_*`. Never present in the workspace
  during a run.
- `reference/` — a reference solution (overlay). `naive/` — a plausible solution that passes the visible tests but
  misses at least one stated requirement (overlay).

Validity checks (`scripts/b1_validate_tasks.py`, run and committed before freezing): the starting state fails at least
one visible test; `reference` passes all visible and hidden tests; `naive` passes all visible tests and fails at
least one hidden requirement. Hidden tests check behaviour through the public interface stated in the spec, never
implementation structure, so several valid implementations pass.

Independent audit: before freezing, Codex CLI (read-only) audits every hidden assertion against the numbered
requirement it claims to check, flags assertions not justified by the spec and ambiguous requirements. Findings and
resolutions are in `TASK_AUDIT.md`. Selection rule: tasks cover distinct capability families (feature with edge cases,
cross-module bug fix, security-sensitive input handling, behaviour-preserving refactor, stateful invariants, data
export format, SQL safety, time-window logic); they were written before any B1 run and are not filtered afterwards.

## 4. Runs and order
- 8 tasks x 2 arms x 3 repetitions = **48 runs**, all counted; the full matrix is required for the main decision.
- Order: blocks of (task, repetition); arm order inside each block and block order are randomised with the frozen
  seed **20261005** (`random.Random(20261005)`); the schedule is generated and committed before running.
- Fresh temporary workspace per run (outside `workspace/`), deleted after evidence is saved.
- One runner pilot (one task, both arms) validates the harness; **excluded** from results and declared as such.

## 5. Scoring (isolated, after each run)
- The final state of the workspace is exported (production files only: everything except `tests/`, any `conftest.py`,
  `pytest.ini`, `pyproject.toml`/`setup.cfg` pytest sections, `.project/`, `graphify-out/`, caches) into a clean
  scoring directory, together with the task's **original** visible tests and its hidden tests (immutable copies).
- pytest runs there with a timeout, `-p no:cacheprovider`, and an assertion that the number of collected tests equals
  the expected count (a mismatch = scoring error, investigated, never silently accepted).
- Every run's final artifact is scored, including failed/errored runs (a run that produced nothing scores 0).
- **Primary metric: requirement pass rate** = requirements whose tests (hidden + the visible ones mapped to it) all
  pass / total requirements of the task. Each requirement weighs 1, regardless of its number of assertions.
- Secondary: visible tests green; regressions (visible tests that passed in the starting state and fail at the end);
  static scanner blocking findings in the final production files; Developer calls and tokens; Claude calls and
  tokens (input/output/cache, "missing" if not reported — never 0); wall time; invalid Developer replies; final
  pipeline status; operational success (run finished without infrastructure failure).
- No LLM-as-judge.

## 6. Analysis and decision rule (fixed)
Unit of analysis: the task. For each task t: `d_t = mean_reps(treatment) - mean_reps(control)` (requirement pass
rate, percentage points). Estimate `D = mean_t(d_t)` and a **90% percentile bootstrap interval over tasks** (resample
the 8 tasks with replacement, 10,000 resamples, seed 20261005).
- **GO**: lower bound > 0 **and** D >= +10 pp, **and** no veto.
- **NO-GO**: upper bound < +10 pp (confidently below the relevance margin).
- **UNCLEAR**: anything else, or an incomplete matrix.
- Vetoes (turn a GO into UNCLEAR): treatment has more regressions in total, or more static blocking findings in total.
- Cost is reported (Gemini tokens, Claude calls/tokens, wall time per arm), not part of GO/NO-GO; a GO with > 3x
  wall time or > 3x Developer+Reviewer calls is labelled "GO, costly".
- Also reported, not decisive: per-task deltas, sign of each task, operational success rate per arm.

## 7. Errors, quota and invalid output
- A pinned model with no fallback: a provider error (quota/429, 5xx, timeout) ends the run with `error`.
- Infrastructure failure (provider error, CLI unavailable, harness crash) -> **one** restart of that run from scratch
  after a 60 s backoff; the failed attempt's evidence is kept. If the restart fails too, the run is
  `infrastructure_failure`: it is scored as-is for "operational success" and excluded from the quality decision
  **for that run only**; if it leaves a task with no valid run in an arm, the matrix is incomplete -> UNCLEAR.
- Invalid model output (empty/unparseable Developer reply after its retry, unusable review) is **not**
  infrastructure: the run counts with whatever it produced.
- A run whose model identity differs from the pinned one is invalid (restart rule applies).
- Budget cap: Gemini <= 3,000,000 input tokens, Claude CLI <= 150 calls for the 48 runs; reaching it stops new
  runs -> incomplete matrix -> UNCLEAR, partial data reported.

## 8. Recorded per run
Run id, arm, task, repetition, block position, start/end time, effective configuration (no secrets), product commit,
every individual provider attempt (role, provider, model requested, outcome, latency, usage or "missing"), iteration
records, final status, scoring output (per-test and per-requirement), machine load at start.

## Amendments

### A1 (2026-10-05): same-model retries on HTTP 503/429 (approved by the user before any counted run)

- **Reason:** the runner pilot (T5, both arms; `pilot/`, `STATUS.md`) hit HTTP 503 "high demand" on the first
  `gemini-3.8-flash` call in both arms. Availability was intermittent, an external provider problem.
- **Option chosen by the user:** (a) keep the pinned model and retry transient errors on the same model. Option (b),
  another model, was rejected. This amendment is committed, with `check.py` passing in both modes, before any counted
  run.
- **Policy (frozen):** identical in CONTROL and TREATMENT, applied to every provider call of every role through the
  runner (`scripts/b1_benchmark.py`: `call_with_retries`, `RETRY_WAITS_S`).

| Aspect | Rule |
|---|---|
| Retried errors | Only transient ones: `ProviderError` with HTTP status 503 or 429, and `RateLimitError` (includes a Claude CLI usage limit). |
| Not retried | Any other error (other 5xx/4xx, timeouts, malformed output): raised as before. The product's own single transport retry on 5xx (`openai_compat._post`) is unchanged and identical in both arms. |
| Retries and waits | At most **5 retries** per provider call, waiting **30, 60, 120, 180 and 240 s** before each (deterministic, no jitter; at most 630 s of waiting per call). |
| Model and provider | Every retry uses the **same provider instance and the same model**. No fallback is enabled (`DEVELOPER_FALLBACK=""`, `REVIEWER_FALLBACK=""`, `PROVIDER_FALLBACK_ENABLED=false`) and the model is never changed. |
| Exhaustion | The last error is raised. With no fallback the run ends in `error` and is classified `infrastructure_failure` (section 7: one restart of the whole run; if it fails again, it is excluded per run and reported as an operational failure). It is never scored as a worse model result. |
| Records | Each attempt: `call_id`, `retry`, role, provider, model requested, outcome, transient flag, error, `waited_before_s`, latency, usage or "missing", `final`. |
| Operational metrics per run | `provider_calls`, `retries`, `backoff_wait_s`, `wall_time_s` and `wall_time_excl_backoff_s`. |
| Quality metrics | Unaffected: only a successful response is ever returned to the pipeline, and the requirement pass rate is computed from the final artifact as before. |

- **Stability gate (from `STATUS.md`, enforced by `campaign`):**
  - At least two passing checks at least 30 minutes apart, the latest within the last 3 hours and not followed by a failed check.
  - A passing check is 5 minimal calls to `gemini-3.8-flash`, none 503/429, each under 30 s, without retries (`b1_benchmark.py stability`; recorded in the ledger).
  - Then the two T5 pilots are repeated; the campaign starts only if the latest pilot of each arm is `valid`.
- **Stop rule:** if instability prevents completing the campaign even with this policy, the campaign stops and the situation is reported. Neither the model nor the protocol is changed automatically.
