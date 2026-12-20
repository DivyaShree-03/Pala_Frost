# Pala V2 release acceptance tests

Approved 19 Dec 2026. All rows initially BLOCKED until evidence is collected.
Do not downgrade thresholds, replace real data with synthetic data, or remove a required row without approval. Use labelled synthetic fixtures for deterministic branches only.

| ID | Requirement | Pass condition | Evidence |
|---|---|---|---|
| T01 | Android application | APK installs and launches on a physical Android phone; approved local or AWS HTTPS backend reachable | Device/OS, build log, install/launch proof and backend health check |
| T02 | Location | GPS consent/manual selection; correct supported point; denial/timeout/unsupported and uncertain location never silently maps | Automated geolocation/mapping tests (test_t02.py) and device test |
| T03 | Real weather | Genuine forecast saved with source, fetch/issue distinction, correct 18:00–08:00 IST window; errors/missing values explicit | Automated ingestion tests (test_t03.py) and saved actual response/provenance |
| T04 | Risk assessment | All supported decision states deterministic; fresh, stale, missing, malformed, conflict, and safety boundaries; uncertainty never becomes minimal; no unsupported probabilities | Automated rule tests (test_t04.py), source/rationale and owner review |
| T05 | In-app alerts | Correct eligible alert, persisted across restart, same logical alert not duplicated; TEST/REPLAY never live; stale/uncertain/missing never generate actionable alert; background notification only for fresh eligible LIVE cold signals | Automated alert/store/eligibility tests (test_t05.py, NotificationEligibilityTest) and physical app inbox evidence |
| T06 | Forecast comparison | At least 10 distinct aligned station-nights with independent recorded observations; archived run genuinely available before cutoff, source provenance, errors/coverage and missing cases reported; no claim of field frost accuracy | Automated evaluation tests (test_t06.py), real comparison dataset/report and owner review |
| T07 | Accessibility | English, Hindi, touch targets and actual spoken Hindi/English verified on device; no incorrect-language fallback; no untranslated critical warning | Actual device test and bilingual reviewer sign-off; automated presentation tests if useful |
| T08 | Market information | Genuine dated mustard price data with market/source/unit or a tested official AGMARKNET market-information link; no invented price | Real response or tested link, reporting date if price displayed |
| T09 | User comprehension | At least ten consenting intended-user trials; >=90% correctly identify both risk and next action unassisted within 30 s | Anonymous timed trial records; proxy results reported separately |

## Test execution

Use project-local Python (`tests/test_t02.py`, `test_t03.py`, `test_t04.py`, `test_t05.py`, `test_t06.py`) plus `cloud/tests/test_cloud_handlers.py` and Android `NotificationEligibilityTest`. The runner executes each release module independently and blocks empty/partial-skipped tests. Cross-check actual test coverage against the row; mere test count cannot prove coverage. Use emulator and real physical-device tests for UI, capturing the results with the relevant evidence. Never modify or disrupt the separate `pala-dev` stack during testing.

Every row needs evidence of the exact current code. Run `python tools/pala_eval.py --fingerprint` to obtain the source fingerprint (use `py -3.12` on Windows). Record actual per-row review in `evidence/results.json`, local only, using the template. Reference artifacts within the new root. A reviewer must inspect logs and actual test output; the report runner checks file existence and evidence completeness, not truth of the human attestation.

T09 records all target-user trials including unsuccessful ones; each has a unique anonymized id, intended_user boolean, seconds, risk_correct, action_correct, and unassisted booleans. A proxy is not a target user and cannot count in the primary result. Do not store names or private farm data. Every row has PASS/FAIL/BLOCKED; evidence absent or stale is blocked, not pass. See `tools/pala_eval.py --help`.
