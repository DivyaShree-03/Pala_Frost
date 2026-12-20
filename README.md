# Pala V2 — Uncertainty-Aware Cold-Weather Decision Support for Mustard Farmers

Pala V2 is a bilingual (English / Hindi) Android mobile application and serverless backend built to help mustard farmers in Rajasthan assess overnight cold-weather signals transparently, without hiding forecast disagreement or fabricating frost certainty.

> **Current Validation Status:** Automated & cloud architecture verified (`PASS=3 / FAIL=0 / BLOCKED=6` in `[reports/latest.md](reports/latest.md)`). `T03`, `T04`, and `T08` pass; `T01`, `T02`, `T05`, `T06`, `T07`, and `T09` remain honestly `BLOCKED` pending physical-device testing, verified pre-cutoff forecast publication timestamps, field-level frost observations, and `>= 10` timed farmer comprehension trials. **Actionable live frost warnings remain disabled.**

---

## Architecture

| Layer | Technology | Purpose |
|---|---|---|
| Mobile App | React, TypeScript, Capacitor Android | Mobile-first UI (Home, Insights, Market, Alerts), curved bottom nav with contextual `Listen` button (`PalaTtsPlugin`), runtime GPS consent (`PalaLocationPlugin`), private on-device persistence |
| Background Alerts | Android `WorkManager` (`ColdWeatherWorker`) | 60-minute `NetworkType.CONNECTED` background checks for opted-in users with `churu_wmo_42170` confirmed; opens Alerts on notification tap; strict `12 h` freshness and `(location, night)` deduplication |
| Cloud Backend (`pala-v2-dev`, `ap-southeast-2`) | AWS SAM (`cloud/template.yaml`): API Gateway HTTP API, Read-Only API Lambda (`ApiFunction`), Weather/Market Ingestion Lambda (`WeatherAssessmentFunction`), DynamoDB (`pala-v2-dev-state`), EventBridge Scheduler, SSM Parameter Store (`SecureString`), 7-day CloudWatch LogGroups | `ApiFunction` serves persisted DynamoDB weather, market, alerts, and bundled Churu research (`ReadOnlyApiRole` has zero write/SSM access; HTTP API throttled at 10 req/s, burst 20). `WeatherAssessmentFunction` runs at 00:30, 08:30, and 16:30 IST (`Asia/Kolkata`) with a 12 h AGMARKNET cache guard. |
| Local Backend (Dev Parity) | Python, FastAPI, SQLite (`backend/`) | Exact rule parity (`5.0 °C` screening proxy, 7 NWP models, 14-hour `18:00–08:00 IST` window, 12 h staleness guard, AGMARKNET client) |

---

## Data Sources

- **Forecasts:** Open-Meteo API across 7 deterministic global models (`ECMWF IFS`, `NOAA GFS`, `DWD ICON`, `JMA`, `GEM`, `Météo-France ARPEGE`, `UKMO`).
- **Independent Weather Observations (Phase 1B):** NOAA GHCN-Hourly (`INM00042170`, Churu) and Ogimet SYNOP (`WMO 42170`).
- **Agricultural Market Prices:** Official Government of India AGMARKNET dataset via `api.data.gov.in` resource `9ef84268-d588-465a-a308-a864a43d0070` (server-side API key stored in AWS SSM `SecureString` `/pala-v2-dev/data-gov-in-api-key` or untracked `backend/.env`), with district-first + Rajasthan-wide fallback and official `https://agmarknet.gov.in/` portal link.

---

## Scientific Validation Methodology & Limitations

- **Evaluated Station:** Churu (`WMO 42170` / `INM00042170`, `28.25°N, 74.92°E`).
- **Overnight Window & Fair Alignment:** `18:00–08:00 IST` (`12:30–02:30 UTC`), evaluating the 4 identical synoptic hours (`15:00Z`, `18:00Z`, `21:00Z`, `00:00Z`; `03:00Z` = `08:30 IST` excluded from primary metrics and cross-checked separately).
- **Preliminary Results (`evidence/t06_validation_report.md`):**
  - **December 2026 Single Runs (00:00 UTC init, `N=10` valid / `15` attempted):** ECMWF IFS MAE `1.230 °C` (RMSE `1.390 °C`, bias `+0.990 °C`); 7-Model Ensemble Median MAE `1.280 °C` (RMSE `1.399 °C`, bias `+0.940 °C`); Persistence MAE `1.840 °C`.
  - **January 2026 Previous Runs Day-1 Fixed-Lead Benchmark (`N=19` valid / `30` attempted):** 7-Model Ensemble Median MAE `0.895 °C` (RMSE `1.012 °C`, bias `-0.084 °C`); ECMWF IFS MAE `0.953 °C` (RMSE `1.156 °C`, bias `-0.816 °C`); Persistence MAE `2.553 °C`.
  - **Representative Cold Night (12 Jan 2026, Churu):** GHCNh observed `2.0 °C` vs ECMWF `2.2 °C` vs 7-Model Median `3.4 °C` (mean inter-model range `7.11 °C` across January).
- **Key Limitations:**
  - Open-Meteo Single Runs expose model initialization times, not independently verified publication timestamps (December evaluation used assumed `4.5–6.0 h` delays), keeping `T06` **BLOCKED**.
  - Screen air temperature (`5.0 °C` experimental threshold) is **not** field-level canopy frost validation.
  - Other demonstration areas (`Bharatpur`, `Fatehpur`, `Harsawa Bara`, `Jhunjhunu`, `Nagaur`, or arbitrary GPS coordinates) display live local weather without cold-weather screening (`"Frost assessment unavailable"`) and without applying Churu's validation to them.

---

## Setup & Verification Commands

### 1. Local Development (FastAPI + SQLite)
```powershell
# Optional: create untracked backend/.env with DATA_GOV_IN_API_KEY=<your-key>
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

### 2. Frontend & Android APK Build
```powershell
# Configure untracked frontend/.env.production with:
# VITE_API_BASE_URL=https://kh8fcx73ph.execute-api.ap-southeast-2.amazonaws.com/v1
npm --prefix frontend run typecheck
npm --prefix frontend run build
cd frontend; npx cap sync android; cd ..
cd frontend\android; .\gradlew.bat testDebugUnitTest assembleDebug --no-daemon; cd ..\..
```
Debug APK output: `frontend/android/app/build/outputs/apk/debug/app-debug.apk`.

### 3. Automated Tests & Acceptance Report
```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m unittest discover -s backend\tests -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s tools -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s cloud\tests -p "test_*.py"
.\.venv\Scripts\python.exe tools\pala_eval.py
```

### 4. AWS SAM Validation (`pala-v2-dev`)
```powershell
sam validate --lint --template-file cloud\template.yaml --profile pala --region ap-southeast-2
sam build --template-file cloud\template.yaml --build-dir cloud\.aws-sam\build
```

---

## Demo Workflow

1. **Home & GPS:** Tap **Use my location** -> grant/deny permission cleanly -> confirm Churu suggestion (never silently assigned) or select manually (`Churu`, `Bharatpur`, `Fatehpur`, `Harsawa Bara`, `Jhunjhunu`, `Nagaur`).
2. **Bilingual & Listen:** Switch **EN / हिंदी** and tap the raised central **Listen / सुनें** button for contextual native Android TTS on every tab.
3. **Insights:** View Churu Jan/Dec validation graphs & tables when Churu is selected; unvalidated areas honestly show `"Historical validation unavailable"` with an optional Churu case study link.
4. **Market:** Inspect dated Rajasthan AGMARKNET crop cards (`₹.../quintal`, mandi name, district, source, and official `agmarknet.gov.in` link).
5. **Alerts & Background Opt-In:** Open header Bell -> view current informational status (`Live warnings disabled`), toggle **Cold-night alerts** (`POST_NOTIFICATIONS` permission -> 60-minute `WorkManager` job when Churu is confirmed). In debug builds, `adb shell am start -n in.pala.v2/.MainActivity --ez debug_cold_demo true` posts a clearly labelled `[DEBUG DEMO]` notification whose tap opens Alerts without affecting `LIVE` data.
