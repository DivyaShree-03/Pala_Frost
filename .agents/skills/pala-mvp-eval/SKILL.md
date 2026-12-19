---
name: pala-mvp-eval
description: Run Pala V2's approved T01–T09 release tests, record honest evidence, generate a pass/fail/blocked report, and fix and re-run the smallest failing scope. Use only in the Pala V2 project when hardening, validating, or checking release readiness.
---

# Pala V2 release evaluation

1. Verify the working directory is the new Pala V2 project, not the original WinterHacks repository. Read PROJECT.md and TEST.md. Show the agreed test table or relevant row before running it. Respect the deadline and the scope.
2. Identify hot zones implicated by any proposed code change. Double check with the owner and wait for explicit approval before editing them. Do not deploy, use AWS, modify Telegram, or manufacture evidence.
3. Implement focused tests mapped to each automated row in tests/test_t02.py through test_t06.py. Exercise actual behavior, edge cases and failure paths, not tautologies or fixtures that masquerade as real results.
4. Collect evidence from actual commands, official data, device checks and approved human reviews. Use independent observed station measurements, archived forecasts available before the decision cutoff, and honest matching/exclusion records. Never infer actual frost from air temperatures alone. Store sanitized evidence under evidence/ (git-ignored). Ask for missing device/human inputs rather than inventing results. Keep failed trials.
5. Run from the project root:
   - Windows: `py -3.12 tools/pala_eval.py --fingerprint`
   - Fill evidence/results.json using evidence_template.json, current fingerprint, actual UTC/IST timestamps, details, and relative artifact paths. Only attest PASS after reviewing all row conditions. For T09 enter every anonymized trial with its timings and correctness; do not omit failures.
   - Windows: `py -3.12 tools/pala_eval.py`
   - Other systems: use `python3` instead. Reports are written to reports/latest.md and reports/latest.json. Exit 0 means all rows passed, 1 means one or more failed, 2 means incomplete/blocked. The runner executes standard test files and reports the evidence attestations; it does not magically verify the truth of an observation or user study.
6. Examine the report. Fix the smallest failing implementation, not the test expectation. If a hot zone is affected, ask for approval before fixing. Re-run affected tests; on changed source refresh evidence rather than reusing old attestations. Run the full table before release.
7. If a secondary feature repeatedly fails, propose cutting or simplifying it; wait for approval before changing TEST.md. Never remove a core safety or verification row to make the report green. Report blockers precisely. Stop when all rows pass or a genuine blocker requires the owner. Never claim a scientifically validated forecast or farmer impact based only on tests.

For T06, first show the proposed station, date, forecast issue/availability cutoff and matching protocol. Compare identical sample windows per strategy, retain missing counts, and separate exploratory from held-out comparisons. Never change scoring weights based only on the sample used to evaluate them.
