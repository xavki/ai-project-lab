- **D1 — HIGH — `scripts/b3_harness.py:70`, `:280`, `:375`: pytest bypasses isolation.** Claude can edit `test_visible.py` to read the repository’s hidden tests, then run an allowed pytest command and receive their contents. Scored production code also executes without filesystem/network isolation and inherits environment secrets, including paid credentials if present. **Minimal fix:** sandbox all model-controlled execution, deny access outside its workspace/scoring directory, disable network, and remove provider credentials from child environments.

- **D2 — HIGH — `scripts/b3_harness.py:398`, `:555`, `:569`: restarts do not enforce the original freeze.** After some runs, committing changed tasks or rules produces a clean tree; restarting accepts the new HEAD and combines old and new results. **Minimal fix:** persist the campaign’s freeze identity before execution and reject mismatches on every restart, before provider calls.

- **D3 — MEDIUM — `scripts/b3_harness.py:45`, `:314`: scoring dependencies escape the freeze guard.** Uncommitted changes to `ai_lab/security/scanner.py` or its dependencies are accepted, although they can change security vetoes and the verdict. **Minimal fix:** include the scoring dependency closure in the frozen paths or verify its recorded hashes.

Verification limitation: permitted pytest aborted before collection because the read-only sandbox provides no writable temporary directory. Task validity was reviewed statically against the recorded validation results.

1. OK  
2. OK  
3. D1  
4. D2, D3  
5. D1  
6. OK  

**NOT READY**