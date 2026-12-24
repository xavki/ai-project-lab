---
name: systematic-debugging
description: Fixing failures from evidence
triggers: failing, failed, error, errors, traceback, exception, bug, fix, broken, crash
roles: developer
ecc: error-handling
---
- Read the failing output first: the first error is usually the cause, later ones are consequences.
- Form one hypothesis, change the smallest thing that tests it. Do not rewrite unrelated code.
- Fix the root cause, not the symptom. If the test itself is wrong, fix the test and say why in SUMMARY.
- Handle errors explicitly: specific exception types and useful messages; no bare `except:` that hides problems.
