# Phase 1B — Weather Ingestion (T03) and Scientific Validation (T06)

Date: 2026-12-19 (IST)
Station: **Churu, Rajasthan** (`WMO 42170`, `GHCNh INM00042170`, `28.2500°N, 74.9167°E`, elevation `291.0 m`)

## 1. Predeclared Validation Protocol

- **Overnight Window:** `18:00–08:00 IST` (`12:30 UTC` day `D-1` to `02:30 UTC` day `D`).
- **Observed Timestamps Matched:** Exact 3-hourly NOAA GHCNh synoptic reports inside the window: `15:00 UTC (D-1)`, `18:00 UTC (D-1)`, `21:00 UTC (D-1)`, `00:00 UTC (D)` (`20:30, 23:30, 02:30, 05:30 IST`). `03:00 UTC` (`08:30 IST`) is **strictly excluded** from the primary window.
- **Quality & Completeness Rules:** Only GHCNh observations with `temperature_Quality_Code in {"", "1", "5"}` are accepted. Any night missing any of the 4 observed hours, missing a complete prior night `D-1` (required for the persistence baseline), or missing any of the 7 models at any of the 4 hours is transparently excluded so every model and baseline is evaluated on the exact identical sample.
- **Two Separate Regimes:**
  1. **December 2026 Pre-Night Forecast Evaluation (`single_run`):** Open-Meteo Single Runs API (`run=(D-1)T00:00 UTC`, `15.0–24.0 h` lead). Assumed publication delays (`4.5–6.0 h`) precede the `18:00 IST` (`12:30 UTC`) decision cutoff. **Qualification:** Open-Meteo exposes initialization time only, not independently verified publication timestamps; therefore full `T06` acceptance remains **BLOCKED** (preliminary temperature-validation evidence only).
  2. **January 2026 Fixed-Lead Retrospective Benchmark (`previous_runs_day1`):** Open-Meteo Previous Runs API (`temperature_2m_previous_day1`, `24 h` prior fixed-lead benchmark; not an exact reconstruction of a particular issuance time).
- **Experimental Threshold Note:** The `<= 5.0°C` cold-temperature threshold is an experimental air-temperature evaluation proxy only, **not** a validated crop frost (`pala`) threshold.

## 2. Model Performance Summary

### A. December 2026 Single Runs (`00:00 UTC` init on `D-1`, `n = 10` valid nights out of `15` attempted)

Excluded `5` nights (`2026-12-03`, `2026-12-07`, `2026-12-08`, `2026-12-11`, `2026-12-14`) due to unavailable/empty upstream runs or transient connection drops (`jma_seamless`, `gem_global`, `ukmo_global_deterministic_10km`, `icon_global`).
Inter-model overnight-min spread: mean range `6.20°C`, max range `7.90°C`, mean stdev `2.33°C`.

| Strategy | N | MAE (°C) | RMSE (°C) | Bias (°C) | Max Abs Err (°C) | Obs <=5°C | Pred <=5°C | Hits | Misses | False Pos |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **ECMWF IFS** | 10 | **1.230** | **1.390** | +0.990 | 2.100 | 1 | 0 | 0 | 1 | 0 |
| Ensemble Median (7 models) | 10 | 1.280 | 1.399 | +0.940 | 2.100 | 1 | 0 | 0 | 1 | 0 |
| JMA | 10 | 1.500 | 1.582 | -1.180 | 2.100 | 1 | 1 | 1 | 0 | 0 |
| Persistence (prior night) | 10 | 1.840 | 2.382 | -0.040 | 4.600 | 1 | 2 | 1 | 0 | 1 |
| DWD ICON | 10 | 1.940 | 2.192 | +1.840 | 3.300 | 1 | 0 | 0 | 1 | 0 |
| Météo-France ARPEGE | 10 | 2.040 | 2.193 | +2.040 | 3.200 | 1 | 0 | 0 | 1 | 0 |
| GEM | 10 | 2.060 | 2.181 | -2.060 | 3.500 | 1 | 2 | 1 | 0 | 1 |
| UKMO | 10 | 2.270 | 2.630 | -2.270 | 5.300 | 1 | 2 | 1 | 0 | 1 |
| **NOAA GFS** | 10 | **3.430** | **3.815** | +3.270 | 6.200 | 1 | 0 | 0 | 1 | 0 |

### B. January 2026 Fixed-Lead Benchmark (`previous_runs_day1`, `n = 19` valid nights out of `30` attempted)

Excluded `11` nights (`5` missing `21:00 UTC` GHCNh observations + `6` missing complete prior night for persistence).
Inter-model overnight-min spread: mean range `7.11°C`, max range `10.70°C`, mean stdev `2.50°C`.

| Strategy | N | MAE (°C) | RMSE (°C) | Bias (°C) | Max Abs Err (°C) | Obs <=5°C | Pred <=5°C | Hits | Misses | False Pos |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Ensemble Median (7 models)** | 19 | **0.895** | **1.012** | **-0.084** | **1.600** | 5 | 3 | 3 | 2 | 0 |
| **ECMWF IFS** | 19 | **0.953** | **1.156** | -0.816 | 2.800 | 5 | 7 | **5** | **0** | 2 |
| UKMO | 19 | 1.116 | 1.344 | -0.642 | 2.900 | 5 | 8 | 5 | 0 | 3 |
| Météo-France ARPEGE | 19 | 1.184 | 1.509 | +0.574 | 3.300 | 5 | 0 | 0 | 5 | 0 |
| DWD ICON | 19 | 2.058 | 2.428 | +1.932 | 5.100 | 5 | 0 | 0 | 5 | 0 |
| Persistence (prior night) | 19 | 2.553 | 3.262 | +0.289 | 7.300 | 5 | 5 | 2 | 3 | 3 |
| JMA | 19 | 2.784 | 3.373 | -2.047 | 6.200 | 5 | 8 | 3 | 2 | 5 |
| NOAA GFS | 19 | 3.142 | 3.467 | +2.963 | 5.400 | 5 | 0 | 0 | 5 | 0 |
| **GEM** | 19 | **3.189** | **3.369** | -3.021 | 5.300 | 5 | 13 | 5 | 0 | 8 |

## 3. Representative Cold-Night Case (`2026-01-12`, Churu WMO 42170)

- **Observed GHCNh 4-hour sampled minimum:** `2.0°C` at `00:00 UTC` (`05:30 IST`; earlier hours: `8.0°C` at `15Z`, `5.2°C` at `18Z`, `3.2°C` at `21Z`). Separate Ogimet SYNOP `03:00 UTC` Section 3 `2sTTT` continuous minimum was `1.3°C`.
- **Model predictions (`previous_runs_day1`):**
  - ECMWF IFS: `2.2°C` (`+0.2°C` error)
  - UKMO: `3.4°C` (`+1.4°C` error)
  - Ensemble Median (7 models): `3.4°C` (`+1.4°C` error)
  - Météo-France ARPEGE: `5.3°C` (`+3.3°C`, missed `<=5°C`)
  - DWD ICON: `6.9°C` (`+4.9°C`, missed `<=5°C`)
  - NOAA GFS: `7.0°C` (`+5.0°C`, missed `<=5°C`)
  - GEM: `-1.6°C` (`-3.6°C`)
  - JMA: `-2.3°C` (`-4.3°C`)
  - Persistence (`2026-01-11`): `2.7°C` (`+0.7°C`)
- **Inter-model disagreement:** `9.3°C` spread (`-2.3°C` to `+7.0°C`).

## 4. Key Limitations & Separate `03:00 UTC` Cross-Check

- Across `20` matched nights with Ogimet `03:00 UTC` (`08:30 IST`) Section 3 `2sTTT` reports, the GHCNh 4-hour sampled minimum (`05:30 IST` latest hour) was consistently `0.1°C` to `2.0°C` warmer than the continuous `03:00 UTC` minimum because Churu's winter diurnal minimum commonly occurs near sunrise (`~06:30–07:30 IST`).
- Stevenson-screen air temperature (`~1.5–2 m`) does not verify ground-level crop frost (`pala`).
- Operational risk thresholds, location mapping rules, agricultural recommendations, and alert eligibility remain unchanged pending owner review.
