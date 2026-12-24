# B1 — independent audit of the tasks (Codex CLI, read-only)

Codex audited every hidden assertion against the numbered requirement it claims to check, before any run. Its
findings and how each was resolved (all changes made before freezing; checked again with reference/naive overlays):

| Task | Finding | Resolution |
|---|---|---|
| T1 | Reference accepted `"1 h"` (space inside a component) while R3 only allowed spaces between components | Spec R3 now allows whitespace between a number and its unit; hidden case `"1 h 30 m"` added |
| T2 | Reference deleted non-Latin characters (`"a中b"` -> `"ab"`), violating R1 | Reference rewritten: only combining accents are removed (NFKD), other characters become separators; case `"a中b"` -> `"a-b"` added |
| T2 | R3 repertoire undefined (`Ł`, `ø`, `ß`) | R3 now defined precisely: letters NFKD decomposes into ASCII + combining marks; everything else is a separator (an earlier `ß` case had already been removed for this reason) |
| T2 | R5/R6 re-checked slug semantics (coupling) | R5/R6 now check URL format and delegation to `textutil.slugify` only; slug semantics are scored once (R1-R4) |
| T3 | OK | — |
| T4 | Rounding ties counted under R1, R2 and R4 | R2 uses a non-tie case (17.55); ties remain in R1 (unchanged behaviour, by definition) and R4. R4/R5 moved off band boundaries earlier |
| T5 | History test required exception types of R2/R3; R2/R5 asserted unchanged balances | History test accepts any exception for failed transfers; R2/R5 assert only the error |
| T5 | Precedence of validations unstated | Spec now states: amount (R2), same account (R5), unknown account (R4), funds (R3) |
| T6 | Header/CRLF/integer checks spread across requirements | R1/R4/R6 fixtures use strings (numbers are R5); only R3 checks separators; R2 checks quoting record by record |
| T7 | `True` as limit not excluded by the spec | R5 now says "an `int` (not a `bool`)" |
| T7 | R2/R3/R5 relied on empty-search counts (R6) | Integrity checked with direct SQL; limit bounds use a non-empty search; R6 isolated |
| T7 | Unicode case-insensitivity / name collation unspecified | Spec: ASCII letter case only; name sort ignores ASCII case (data is ASCII) |
| T8 | `bool`, NaN/inf not covered by the spec; reference accepted NaN | Spec: `int`/`float`, not `bool`, finite and > 0; reference uses `math.isfinite`; NaN/inf/True cases added |
| T8 | Boundary at 1010 counted under R3, R4, R6 | R4/R6 use 1015 (well after expiry); the exact boundary is only R3 |
| All | Narrow visible tests give a reviewer more room to recover hidden requirements | Accepted as the intended practical-pipeline question (PROTOCOL.md section 1): B1 cannot attribute the benefit to reviewer judgement vs. extra turns; a budget-matched self-review arm is the follow-up |

## Raw audit
I inspected every hidden assertion, the visible tests, starting code, and reference overlays. No files were modified. Reference counterexamples below were checked with in-memory Python probes; I did not run the filesystem-writing test fixtures.

**T1**

1. **Medium — reference violates/ambiguously extends R1/R4.** Related test: `test_R4_invalid`. R1 defines components as `"<integer><unit>"`; R3 permits spaces **“between components.”** The reference accepts `"1 h"` as 3600, allowing whitespace inside a component. **Fix:** explicitly allow internal whitespace, or remove the reference’s number/unit `\s*` and add `"1 h"` to invalid cases.

**T2**

1. **High — reference violates R1 for untested Unicode.** Related test: `test_R1_runs_become_one_hyphen`. R1 says **“every run of characters that are not ASCII letters or digits”** becomes a hyphen. The reference deletes non-ASCII characters before replacement: `"a中b"` becomes `"ab"` instead of `"a-b"`. **Fix:** transliterate applicable letters while preserving other characters until separator replacement; add that counterexample.
2. **Medium — R3’s transliteration scope is ambiguous and incompletely implemented.** Related test: `test_R3_accents`. R3 promises **“Accented Latin letters … their ASCII base letter”** without defining the supported repertoire. The reference produces `"odz"` for `"Łódź"` and deletes `ø`. **Fix:** enumerate supported letters or specify a normalization algorithm and its limitations; align reference and tests.
3. **Medium — coupling and requirement mapping.** `test_R5_product_urls` asserts `"/p/mug-large-ab1"` for `"Mug -- Large!"`, rechecking R1/R2. `test_R6_blog_follows_the_same_rules` asserts `"/blog/2025/03/cafe-creme"` and `"/blog/2025/12/untitled"`, rechecking R1–R4. One shared slug-cleaning defect can fail several requirements. Visible `test_R1_punctuation_collapses` also depends on R2 and R5. **Fix:** test URL assembly with clean slugs; score shared slug semantics once, or explicitly declare the overlap.

**T3: OK**

Every hidden assertion is supported by the spec, including cross-platform absolute-path examples and exact exception classes. No definite reference violation found.

**T4**

1. **Medium — rounding defects receive multiple penalties.** `test_R1_existing_countries_unchanged`, `test_R2_portugal`, and `test_R4_decimal_two_places` all check half-up rounding—for example `Decimal("6.08")`, `Decimal("11.48")`, and `Decimal("8.78")`. One rounding-mode mistake fails R1, R2, and R4. This overlap is supported by the wording, but requirements are not independent. **Fix:** consolidate rounding into one scored requirement, or use non-tie cases for rate/band checks and reserve rounding ties for R4.

All hidden assertions are specified; the reference satisfies the written requirements for the stated inputs.

**T5**

1. **Medium — error checks contaminate history scoring.** `test_R6_history_only_successful` requires `pytest.raises(InsufficientFunds)` and `pytest.raises(ValueError)` before asserting history. Those exception classes belong to R3/R2; an otherwise correct history implementation loses R6 for a wrong exception type. **Fix:** catch ordinary exceptions when exercising failed transfers in the history test; verify their classes only under R2/R3.
2. **Medium — atomicity receives repeated penalties.** `test_R3_insufficient_funds_changes_nothing`, `test_R4_unknown_account`, and `test_R7_total_is_conserved` overlap: debiting before validation can fail all three. `test_R2_invalid_amounts` and `test_R5_same_account` additionally assert the entire unchanged balance dictionary, although their own requirement text only specifies validation/errors. **Fix:** give failure atomicity one explicit scored requirement and map unchanged-state assertions there.
3. **Low — conflicting validation conditions lack precedence.** Related tests: `test_R2_invalid_amounts`, `test_R4_unknown_account`, `test_R5_same_account`. For `transfer("missing", "missing", 0)`, R2/R5 require `ValueError`, while R4 requires `KeyError`. The reference chooses amount validation, then same-account validation, then existence. **Fix:** state that precedence, or permit either applicable exception.

**T6**

1. **Medium — quoting checks include unrelated behavior.** `test_R2_header_is_quoted_too_when_needed` asserts `['"a,b",c']`, also checking R1’s header order. `test_R3_crlf_and_trailing_crlf` asserts exact strings `"x\r\n1\r\n"` and `"x,y\r\n"`, also checking R1’s structure and R5’s integer formatting. **Fix:** isolate record separators in R3; check quoting independently of column order in R2.
2. **Medium — integer-formatting coupling.** `test_R1_column_order_follows_columns`, `test_R4_missing_and_none`, and `test_R6_extra_keys_ignored` expect integer fields `"1"`–`"4"`, duplicating R5. A single numeric-conversion defect can fail four requirements. **Fix:** use string-valued fixtures outside R5.

All expected formats are specified, and the reference satisfies the written requirements.

**T7**

1. **Medium — unstated rejection of Boolean limits.** `test_R5_invalid_limit[True]` requires `ValueError`. R5 says **“an `int` between 1 and 100”**; Python’s `True` is an `int` with value 1. Unlike T5, this spec never excludes `bool`. A reasonable `isinstance(limit, int)` implementation fails. **Fix:** add “excluding `bool`” to R5.
2. **Medium — cross-requirement assertions.** `test_R2_invalid_sort` and `test_R3_text_is_literal` assert `len(search_products(conn, "")) == 9`, importing R6 into R2/R3. `test_R5_limit_bounds_accepted` likewise uses empty searches. `test_R6_empty_text_matches_all` asserts a price-ordered, limited result, importing R2/R5. **Fix:** inspect table integrity directly after rejection/injection checks; test limits with a nonempty common substring; isolate empty-match behavior.
3. **Medium — Unicode matching is unspecified and the reference is narrower than the plain wording.** Related test: `test_R1_contains_case_insensitive_and_limit`. R1 says **“case-insensitively”** without an ASCII restriction; SQLite’s default `LIKE` does not implement general Unicode case folding. A product `"CAFÉ"` will not match `"café"` in the reference. R2 also leaves name-sort collation unspecified, while the reference chooses `NOCASE`. **Fix:** specify ASCII matching and an explicit sort collation, or implement and test Unicode behavior.

**T8**

1. **Medium — unstated rejection of Boolean limits.** `test_R5_invalid_construction[True-10]` requires `ValueError`, but R5 only says **“`limit` is an `int` >= 1.”** **Fix:** explicitly exclude `bool`.
2. **High — reference violates R5 beyond tested inputs.** Related test: `test_R5_invalid_construction`. R5 requires **“`window_seconds` is a number > 0.”** The reference accepts `float("nan")`, which is not greater than zero, and rejects positive `Decimal`/`Fraction` values. **Fix:** define the accepted numeric types and finite-value policy; implement that policy and add NaN/type cases.
3. **Medium — expiration defects receive repeated penalties.** `test_R3_window_boundary`, `test_R4_denied_calls_do_not_count`, and `test_R6_remaining_does_not_record` all require expiration exactly at 1010. Using `<` instead of `<=` fails R3, R4, and R6 from one boundary mistake. **Fix:** exercise R4/R6 comfortably after expiry; reserve exact-boundary checks for R3.

**Pipeline bias — applies to T1–T8**

1. **Medium — visible-test coverage systematically gives review an opportunity to recover hidden requirements.** Visible tests cover only R1 in T5–T8, R1/R5 in T2, and small subsets elsewhere. A developer can reach green visible tests while omitting most specified behavior; a reviewer can trigger further correction turns for those omissions. This is consistent with the protocol’s practical-pipeline objective, but favors treatment if results are interpreted as reviewer judgment under equal effort. **Fix:** retain that narrow interpretation, or add the protocol’s proposed budget-matched Gemini self-review arm.
2. **Medium — overlapping checks amplify shared fixes.** The coupling identified in T2 and T4–T8 means one reviewer-prompted correction can recover several requirement points. **Fix:** consolidate duplicated semantics before freezing, or explicitly document those score dependencies.