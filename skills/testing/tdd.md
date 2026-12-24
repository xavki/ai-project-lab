---
name: tdd
description: Test-first workflow and meaningful tests
triggers: test, tests, pytest, jest, vitest, tdd, bug, fix, failing, regression, *
roles: developer, reviewer
ecc: tdd-workflow
---
- For each behaviour: write (or update) the test first, make it pass with the smallest change, then refactor.
- A bug fix starts with a test that reproduces the bug.
- Test behaviour through the public interface, not private details. One behaviour per test, descriptive names.
- Cover the main path, boundaries (empty, zero, max, invalid input) and error paths.
- Tests must be deterministic: no network, no real clock/randomness without control, temporary dirs for files.
- Never weaken, skip or delete a test to get green; fix the code instead.
