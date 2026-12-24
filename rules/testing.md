## Testing
- Every behaviour you implement needs automated tests (pytest for Python, the project's runner otherwise).
- Tests must be deterministic: no network, no real time or randomness without control.
- Test the main path and the important error cases; never delete or weaken a test to make it pass.
