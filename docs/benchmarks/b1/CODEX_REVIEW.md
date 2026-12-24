# B1 — independent review of the draft protocol (Codex CLI, read-only)

Reviewed draft: `DRAFT_PROTOCOL.md` (kept for traceability). Codex ran `codex exec -s read-only` on the repository at `6954bc7`; no results existed.

## Decisions (Claude)

| # | Finding | Decision in PROTOCOL.md |
|---|---|---|
| 1 | Equal caps != equal Developer effort | Accepted: B1 measures the practical pipeline (extra turns are part of the treatment); a budget-matched Gemini self-review arm is the follow-up if B1 is GO/UNCLEAR (decided with the user) |
| 2 | Approving stub produces misleading review PASS | Accepted: neutral stub (empty summary/issues/criteria), `review_performed=false`, review never used for scoring |
| 3 | Stub text can reach Developer prompts | Accepted: empty stub summary; prompts captured and audited |
| 4 | Security gate is not "static + secrets only" | Accepted: real policy frozen (deterministic sources incl. dependency audit, AI agent off, precheck off, asserted) |
| 5 | .env / process env / H7 seeds can contaminate | Accepted: effective configuration saved and asserted; zero seeded replies asserted; MAX_PHASE_RETRIES=3, MAX_ITERATIONS=4 |
| 6 | Fallbacks and `-latest`/default models not pinned | Accepted: `gemini-3.8-flash` and `claude-opus-5-5`, explicit, no fallback; identity mismatch invalidates the run. Limitation: Claude CLI identity is the requested `--model` (the CLI reports modelUsage; recorded when available) |
| 7 | Hidden tests may encode the author's preferred solution | Accepted: numbered requirements, behaviour-only tests, reference + naive validation, independent Codex audit of every hidden assertion (TASK_AUDIT.md), fixed selection rule |
| 8 | Scoring inside the mutable workspace | Accepted: isolated scoring of exported production files with immutable tests and a collection-count assertion; every run scored |
| 9 | Categorical 4/6 rule overstates evidence | Accepted with adaptation: task-level paired deltas, 90% percentile bootstrap over tasks; GO = lower bound > 0 and D >= +10 pp (plus vetoes); NO-GO = upper bound < +10 pp; else UNCLEAR. 8 tasks instead of 6 (decided with the user) |
| 10 | Infra exclusions can favour the treatment | Accepted: operational success reported over all scheduled runs; one restart with backoff; exclusion per run only; invalid model output is never infrastructure |
| 11 | Predictable order / budget truncation | Accepted: blocks randomised with a frozen seed; incomplete matrix -> UNCLEAR |
| 12 | Calls counted per chain, not per attempt; cost undefined | Accepted: capture per provider attempt, usage "missing" != 0; cost reported separately, "GO, costly" label |

## Raw review
B1 can test the **total effect of adding the Claude review loop**, but cannot currently attribute improvements to Claude’s feedback rather than extra Gemini work. Its decision rule also permits confident-looking conclusions from weak evidence. No files were modified; no B1 results were evaluated.

1. **High — Equal iteration caps do not mean equal Developer effort.** Control stops when tests and gates pass; treatment can receive additional Gemini turns after review rejection. Phase and global budgets are separate ([loop.py:388](../../../ai_lab/orchestrator/loop.py#L388)); invalid-response retries add calls within an iteration ([loop.py:562](../../../ai_lab/orchestrator/loop.py#L562)).  
   **Fix:** Set `MAX_PHASE_RETRIES=3` and `MAX_ITERATIONS=4` explicitly. Keep early stopping for the operational comparison, but describe extra turns as part of treatment. To isolate feedback value, add a Gemini self-review/correction control with the same fixed turn budget. Do not retrospectively match turn counts based on treatment outcomes.

2. **High — Auto-approval is a stopping-rule substitute, not genuine review evidence.** Approval requires a non-null review object ([loop.py:537](../../../ai_lab/orchestrator/loop.py#L537)). The legacy verdict checks rejection, issues and unmet criteria ([evaluator.py:26](../../../ai_lab/orchestrator/evaluator.py#L26)); EvaluationEngine treats empty criteria as unassessed while an approving stub passes its review check ([engine.py:175](../../../ai_lab/evaluation/engine.py#L175), [engine.py:244](../../../ai_lab/evaluation/engine.py#L244)).  
   **Fix:** Assert shadow mode explicitly. Use an approving stub with empty issues/criteria/tests and no fabricated evidence. Label its approval synthetic; never compare review/requirements evaluation scores between arms. Verify it cannot generate feedback when deterministic gates fail.

3. **Medium — Review changes context and guidance, beyond supplying issue text.** Review issues influence skill selection ([loop.py:645](../../../ai_lab/orchestrator/loop.py#L645)), prioritise file contents ([context.py:187](../../../ai_lab/orchestrator/context.py#L187)), and consume context budget. Review summaries, missing tests and verdict reasons enter feedback ([loop.py:883](../../../ai_lab/orchestrator/loop.py#L883)). Summary generation/reuse disappears only when its capability is actually disabled ([loop.py:953](../../../ai_lab/orchestrator/loop.py#L953), [loop.py:1013](../../../ai_lab/orchestrator/loop.py#L1013)).  
   **Fix:** Freeze context mode, tools, guidance, graph settings and budgets. Capture prompts and selected guidance. Treat these downstream changes as treatment mechanisms, not independently controlled factors.

4. **High — “Static + secrets only” is not the existing security gate.** Dependency auditing runs unconditionally in that gate ([loop.py:673](../../../ai_lab/orchestrator/loop.py#L673)); a configured security provider creates the AI agent ([loop.py:224](../../../ai_lab/orchestrator/loop.py#L224)), and `.env.example` configures Claude for security ([.env.example:116](../../../.env.example#L116)). Claude’s own security issues also block the verdict independently of scanner findings ([evaluator.py:28](../../../ai_lab/orchestrator/evaluator.py#L28)).  
   **Fix:** Explicitly disable the security provider and all precheck capabilities. Define whether dependency auditing remains; freeze its data/environment or bypass it identically in the runner. Assert recorded sources and calls. Describe reviewer security findings as part of treatment.

5. **High — Models are recorded, but not reliably pinned.** The Gemini adapter reports the requested model string, rather than the response’s resolved model ([openai_compat.py:77](../../../ai_lab/providers/openai_compat.py#L77)). Claude records `"default"` when no model is supplied ([claude_cli.py:96](../../../ai_lab/providers/claude_cli.py#L96)); CLI version does not pin that default. A `latest` fallback is mutable. More treatment calls also create more opportunities for fallback.  
   **Fix:** Use one explicit Developer model without cross-model fallback for the primary comparison, and an explicit Claude model. Retain resolved model metadata where available; document unverifiable identity. Run fallback-chain performance as a separate operational analysis.

6. **High — H7 instrumentation can contaminate B1 or undercount attempts.** H7 injects seeded Developer replies ([h7_benchmark.py:192](../../../scripts/h7_benchmark.py#L192)). Its recorder wraps a whole chain invocation ([h7_benchmark.py:199](../../../scripts/h7_benchmark.py#L199)), while the adapter retries 5xx internally ([openai_compat.py:79](../../../ai_lab/providers/openai_compat.py#L79)). Settings inherit `.env` and process variables ([config.py:148](../../../ai_lab/config.py#L148)).  
   **Fix:** Assert zero seeded replies; record every provider attempt, including failures and internal retries. Save a sanitised effective configuration and assert an allow-list of permitted roles/providers. “No captured Claude success” is insufficient.

7. **High — Hidden-test authorship can favour the pipeline.** Tasks deliberately exposing requirements omitted from happy-path tests are especially favourable to a reviewer instructed to assess every criterion ([reviewer.py:22](../../../ai_lab/agents/reviewer.py#L22)). Reference and naive solutions alone cannot establish unbiased coverage.  
   **Fix:** Have an independent author audit each hidden assertion against a specific spec clause, before model runs. Include diverse faulty implementations and valid alternative solutions. Freeze the sampling rationale; limit conclusions to these task types. Use separate pilot tasks to detect ceiling/floor effects without selecting scored tasks from arm performance.

8. **High — Scoring is vulnerable to test tampering and undefined failure outcomes.** The normal runner discovers and executes workspace tests ([tests.py:67](../../../ai_lab/validation/tests.py#L67)); generated changes can alter tests or pytest configuration. Copying hidden tests into that environment does not guarantee trustworthy scoring. The draft leaves collection errors, timeouts and unfinished runs underspecified.  
   **Fix:** Score an immutable final snapshot in an isolated harness with original visible/regression tests restored, controlled configuration and a fixed expected hidden-test denominator. Count skipped/missing assertions as failures. Score algorithmic failures too; report both artifact correctness and successful deliverability. Never choose the best intermediate snapshot using hidden scores.

9. **High — The GO/NO-GO rule ignores uncertainty.** Four positive task deltas can arise from small noisy differences; three repetitions mainly improve within-task precision, not task diversity. “≤2 tasks better” can reject a large concentrated benefit. The stated H0 is an equivalence band, but the rule does not test equivalence.  
   **Fix:** Call 36 runs a pilot. For a fixed rule, require all six tasks and three usable pairs each; estimate the equally weighted task mean and a prespecified task-level 95% interval. **GO:** mean ≥10pp, lower bound >0, and objective safety guardrails pass. **NO-GO for the 10pp target:** upper bound <10pp. Otherwise **UNCLEAR**. Report task breadth descriptively; increase task count for a deployment decision.

10. **High — Pair exclusion can hide treatment reliability costs.** Reviewer outages occur only in treatment; excluding both arms removes that disadvantage. Malformed reviewer output follows a correction path, whereas provider unavailability fails fast ([loop.py:502](../../../ai_lab/orchestrator/loop.py#L502), [loop.py:558](../../../ai_lab/orchestrator/loop.py#L558)).  
    **Fix:** Distinguish external outages from model-output failures, coding failures and scorer defects. Retain every original attempt and retry. Report outage-conditioned correctness separately from operational success, where reviewer unavailability remains a treatment failure. Predeclare retry timing, maximum exclusions and missing-data bounds; do not silently replace failed attempts.

11. **Medium — Ordering, budget truncation and “worth its cost” remain weakly defined.** Alternating arm order is predictable; stopping at a global cap can disproportionately omit later tasks. Paid-token ratios are undefined near zero and omit subscription/failed-attempt costs.  
    **Fix:** Randomise task order and arm order within nearby repetition blocks before running. Reserve budget for complete blocks and declare incomplete experiments UNCLEAR. Freeze absolute cost/latency limits if “worth its cost” determines adoption; otherwise call GO a correctness-only result. Define regression guardrails objectively, using independent final scoring.

The five most important changes, in order:

1. Define the estimand; add an equal-budget Gemini self-review control for feedback attribution.
2. Freeze and assert effective configuration, model identity, security sources and zero seeded replies.
3. Independently audit specifications and hidden tests; isolate immutable scoring.
4. Replace threshold voting with an uncertainty-aware pilot decision rule.
5. Preserve outages and retries in operational metrics; randomise complete run blocks.