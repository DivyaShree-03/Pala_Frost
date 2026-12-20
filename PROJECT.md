# Pala V2 — Project contract

Confirmed by the project owner on 19 December 2026 (IST).
Status: Phases 0–6 implemented and verified on 20 December 2026 (`T03`, `T04`, `T08` PASS; `T01`, `T02`, `T05`, `T06`, `T07`, `T09` BLOCKED). Local FastAPI + SQLite parity and isolated AWS SAM stack `pala-v2-dev` (`ap-southeast-2`, `UPDATE_COMPLETE`, EventBridge Scheduler at 00:30/08:30/16:30 IST, read-only DynamoDB API Lambda, SSM SecureString AGMARKNET key) are deployed alongside Android APK + 60-minute WorkManager checks. Actionable live frost warnings remain disabled pending `T06` and physical/user validation; original `pala-dev` stack remains untouched.

## Outcome

Help a mustard farmer understand tonight's frost risk and the appropriate next step, with weather and market information as secondary daily-use features. Make the core experience understandable without technical expertise.

**One success metric: 90% of intended-user testers correctly identify the frost-risk assessment and an appropriate next action within 30 seconds of opening Pala at the beginning of the location-to-assessment task, without assistance.** The 30-second limit is part of the definition of a successful trial, not a separate success metric.

**One deadline: 21 December 2026 at 00:00 IST (midnight after completing 20 December).**

Record the actual numerator, denominator, timings, task prompts, and whether testers are target farmers or proxies. Do not claim the metric has been achieved without user evidence.

## Confirmed context

- Solo hackathon participant in India; UI/UX is the strongest skill, followed by full-stack integration and research.
- Initial audience: mustard farmers at six Rajasthan demonstration locations: Bharatpur, Churu, Fatehpur (Sikar), Harsawa Bara (Sikar), Jhunjhunu, Nagaur.
- These are demonstration locations, not verified individual farms; do not imply farm-level precision.
- Owner reports approximately 36 hours of available effort; actual elapsed time before the deadline is shorter if work begins late on 19 December.
- Android Studio is installed; target an Android application with English and Hindi support.
- AWS account access verified (`pala-dev` stack untouched); Phase 4A/4B/5/6 isolated AWS stack `pala-v2-dev` in `ap-southeast-2` provides DynamoDB persistence, read-only API Gateway HTTPS endpoints, scheduled weather/market ingestion (`cloud/`), and SSM SecureString secret storage without modifying `pala-dev`.
- In-app alerts replace Telegram in the farmer's workflow. The V2 alert display must distinguish current assessments from historical replay and labelled testing.
- Start in a new project directory. Preserve the existing Pala repository and deployment evidence without modifying, deleting, or overwriting either.
- Use Antigravity for implementation, subject to remaining credits. Prefer small, separately verified changes.

## Evidence and integrity

- Never manufacture weather observations, prices, confidence, alert receipts, user tests, or crop-loss claims.
- Use pre-event forecasts and independent observed data for evaluation. Keep source/collection times and limitations visible.
- Temperature agreement is not equivalent to frost prediction accuracy. Field frost validation would require verified frost observations or appropriate field evidence.
- Missing or stale data and forecast disagreement must not silently become a low-risk result.
- Only offer agricultural actions grounded in appropriate official/local guidance; otherwise direct the farmer to official guidance. Do not claim preventive impact without evidence.
- No production rollout or cloud deployment during this local phase.

## Approved MVP boundaries

Keep Android APK, six-location selection (GPS plus manual), real forecast and official IMD reference, uncertainty-aware assessment, persisted in-app alert inbox, Hindi/English and tested audio, a compact historical validation/Insights view, and local preferences. Show genuine dated mustard market prices or provide an official market information link. No accounts, mandatory registration, marketplace transactions, new ML model training, Telegram, cloud deployment, or background push delivery in this release.

Use React + TypeScript, Capacitor (with WorkManager 60-minute constrained background checks), Python + FastAPI + SQLite locally, AWS SAM (`pala-v2-dev`: Lambda, DynamoDB, API Gateway HTTP API, EventBridge Scheduler, SSM Parameter Store) for cloud operation, Open-Meteo, IMD observations/advisories, and AGMARKNET (`data.gov.in`). Keep local development backend parity intact, keep actionable live frost warnings disabled until validated, and never expose credentials in GitHub, APKs, or logs.

## Approved hot zones

**Anytime I'm working in a hot zone, double check with me.**

- Forecast accuracy and temporal/station matching.
- Risk classification, uncertainty and thresholds.
- Location mapping and coverage limits.
- Agricultural recommendations and source fidelity.
- Alert eligibility, mode isolation and duplicate prevention.
- Source authenticity (weather, observations, prices, evaluation evidence).
- Hindi translation and spoken warning accuracy.

Before changing any hot zone, show the exact proposed change and evidence/test plan, request explicit owner confirmation, and wait. Approval of this contract is not blanket approval of all subsequent hot-zone changes. Do not relax a guard or invent data merely to pass a test.

## Release and evaluation workflow

- Use TEST.md (T01–T09) as the release contract. The project-local Antigravity skill is .agents/skills/pala-mvp-eval/SKILL.md; tools/pala_eval.py produces a fail-closed evidence report.
- Evaluate at least ten matched historical station-nights; record all attempted/excluded cases. Fit or select any model only after the owner approves a leakage-safe protocol. Air-temperature accuracy is not field-frost accuracy.
- For usability, aim for at least ten intended-user tests; report proxy trials separately. Success means correct risk and next action, unassisted and within 30 seconds. Do not fabricate user testing.
- At each checkpoint show the test rows, run the relevant tests, save evidence/report, and fix genuine failures. Keep blocked separate from failed and passed. Obtain explicit scope-change approval if an optional feature keeps failing. Never cut a safety/evidence requirement to claim a pass.
- Stop when all approved release rows pass; no additional features thereafter. If external access or actual user testing blocks release, disclose it as blocked, not completed.
- Commit locally in the new project only. Do not push to or modify the original repository, deploy infrastructure, upgrade any AWS plan, or install global tooling without owner direction.
