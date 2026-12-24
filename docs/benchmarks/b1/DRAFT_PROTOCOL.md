# B1 — Does Claude Reviewer improve Gemini Developer? (protocol DRAFT, not frozen)

## Question
Does the pipeline "Gemini Developer -> Claude Reviewer -> normal correction loop" produce better software than
"Gemini Developer alone" with the same test-driven correction loop, and is the difference worth its cost?

## Hypotheses
- H1 (primary): the TREATMENT passes more HIDDEN acceptance tests than the CONTROL.
- H0: no relevant difference (|delta| < 10 percentage points of hidden-test pass rate).

## Arms (identical except the reviewer)
| | CONTROL (Gemini-only) | TREATMENT (Gemini + Claude) |
|---|---|---|
| Developer | Gemini, pinned chain (see Models) | same |
| Visible tests + test-failure feedback loop | yes | yes |
| Reviewer | none: phase accepted when visible tests pass (and the deterministic gates pass) | Claude CLI reviewer, its feedback loops back to the Developer |
| Security gate | deterministic sources only (static + secrets), same in both; AI security agent OFF | same |
| Planner | off (--no-plan, single phase) | same |
| Ollama capabilities | all OFF | same |
| EvaluationEngine | shadow (default) | same |
| Max iterations per phase | 4 | 4 |
| DEVELOPER_INVALID_RETRIES | 1 | 1 |

Rationale: the only manipulated variable is the reviewer. The AI security agent is a second model call that would
confound the comparison; deterministic security stays because it is cheap and identical.

CONTROL implementation: the existing orchestrator with an injected "no-review" reviewer that approves without calling
any model and records `review: skipped (control)`. NOT a product change (benchmark runner only). To verify: the
control must not call Claude at all (asserted from captured provider calls).

## Models (pinned, recorded)
- Developer: `gemini-3.5-flash`, fallback `gemini-flash-lite-latest`; **no claude_cli in the chain** (the production
  chain ends in claude_cli, which would contaminate the control). Actual model of every call is recorded; a pair where
  arms used different Developer models is flagged and analysed separately.
- Reviewer: `claude_cli` (default model of the CLI), same version for all runs (recorded).
- No temperature/seed control is available through these CLIs/APIs: variance is handled with repetitions.

## Tasks (6, fixed before any run; each = starting repo + spec + visible tests + HIDDEN tests)
Each spec states every requirement in prose. Visible tests cover only part of them (the "happy path"). Hidden tests
check the remaining stated requirements (edge cases, validation, security, non-regression). Hidden tests are never in
the workspace during the run; they are copied in only for scoring, after the run ends.
1. T1 feature with edge cases (parsing / validation).
2. T2 bug fix whose root cause is in another module (cross-module).
3. T3 security-sensitive feature (input reaching a path/query/command); spec requires safe handling.
4. T4 refactor that must preserve behaviour (hidden regression tests on untouched paths).
5. T5 API/state change with error handling (exceptions, invariants).
6. T6 small multi-file feature with a documented constraint the visible tests do not check.
(Concrete tasks to be written and dry-checked: reference solution passes visible+hidden; starting state fails
visible; a "naive" solution passes visible but fails some hidden.)

## Runs
- 6 tasks x 2 arms x 3 repetitions = 36 runs. Interleaved per task (T1 control, T1 treatment, T2 control, ...),
  arm order alternated each round to avoid time-of-day bias.
- Fresh temporary workspace per run (same fixture commit), outside workspace/.

## Metrics (objective first)
Primary: hidden-test pass rate per run = passed / total hidden tests.
Secondary: visible tests green (y/n); pre-existing tests broken (regressions); static scanner blocking findings on the
final code; ruff issues added; iterations; Developer calls/tokens; Claude calls/tokens (in/out/cache); wall time;
invalid Developer replies; final status (completed / failed / error).
No LLM-as-judge in the primary decision.

## Decision rule (fixed before running)
Unit of analysis: task (mean over its 3 repetitions per arm). delta_t = treatment - control (hidden pass rate).
- GO: mean delta >= +10 pp AND treatment better on >= 4 of 6 tasks AND no increase in regressions/blocking findings.
- NO-GO: mean delta < +3 pp OR treatment better on <= 2 of 6 tasks.
- UNCLEAR: anything else (or fewer than 5 tasks with valid pairs).
Cost is reported, not part of GO/NO-GO; a GO with > 3x wall time or > 3x paid tokens is labelled "GO, costly".
Ties: a task with |delta_t| < 2 pp counts as a tie (neither better).

## Invalid runs and errors
- Provider quota/5xx/timeouts: retried by ProviderChain fallbacks within the pinned chain; if a run ends with
  `error` due to infrastructure, ONE retry of that run; if it fails again it is `infrastructure_failure` and excluded
  (both arms of that task/repetition are excluded together to keep pairs).
- A run where the Developer model differs between arms: kept, flagged; sensitivity analysis without them.
- Reviewer unavailable (provider down) in TREATMENT: infrastructure_failure (same rule).
- Budget cap: Gemini <= 3M input tokens, Claude CLI <= 150 calls; reaching it stops new runs; partial results
  reported as such.

## Pre-registration
This file + task fixtures + hidden tests + runner are committed BEFORE the first run; the commit hash is recorded
in each run's evidence. Criteria are not changed after seeing results.
