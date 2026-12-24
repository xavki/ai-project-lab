# B3 report: Free-Cloud-First (Groq + Gemini Free) + Claude CLI fallback

Decision: **UNCLEAR** (N=6 paired tasks: exploratory engineering evidence, not strong statistical inference).

Models: Groq `qwen/qwen3.8-27b` (Amendment A1), Gemini Free `gemini-3.8-flash`, Claude CLI `claude-opus-5-5`.

| Metric | Value |
|---|---|
| CONTROL quality (hidden test pass rate) | 100.0% |
| Final TREATMENT quality | 100.0% |
| Tasks lost vs CONTROL | 0 / 6 |
| Free Team Full Pass (no escalation) | 2 / 6 |
| Free Team visible gate pass | 2 / 6 |
| Free Team mean hidden pass rate | 41.7% |
| Claude avoided | 2 / 6 |
| Claude CLI calls (CONTROL / TREATMENT) | 6 / 4 |
| Groq calls / tokens | 6 / 4551 |
| Gemini Free calls / tokens | 12 / 2220 |
| Gemini Paid calls | 0 |
| Infrastructure reliability | 66.7% (4 failures) |
| Security/regression vetoes | 0 |

| Task | CONTROL | Free visible | Free hidden | Final TREATMENT | Escalated | Claude C/T | Vetoes |
|---|---|---|---|---|---|---|---|
| T1 | 100.0% | PASS | 100.0% | 100.0% | no | 1 / 0 | - |
| T2 | 100.0% | FAIL | 50.0% | 100.0% | yes | 1 / 1 | - |
| T3 | 100.0% | FAIL | 0.0% | 100.0% | yes | 1 / 1 | - |
| T4 | 100.0% | FAIL | 0.0% | 100.0% | yes | 1 / 1 | - |
| T5 | 100.0% | FAIL | 0.0% | 100.0% | yes | 1 / 1 | - |
| T6 | 100.0% | PASS | 100.0% | 100.0% | no | 1 / 0 | - |

Consequence (PROTOCOL.md section 7): Results are documented and research is closed; no further benchmark.
