# Phase 1A — Weather Data Source Investigation (Sanitized)

Date: 2026-12-19 (IST)
Scope: Six Rajasthan demonstration locations (Bharatpur, Churu, Fatehpur (Sikar), Harsawa Bara (Sikar), Jhunjhunu, Nagaur). No operational thresholds, location mapping rules, or alert eligibility logic modified.

## 1. Archived Forecast Sources Investigated

1. **Open-Meteo Previous Runs API (`previous-runs-api.open-meteo.com/v1/forecast`)**
   - Verified 100% non-null hourly coverage (`temperature_2m_previous_day1`, `temperature_2m_previous_day2`, `relative_humidity_2m_previous_day1`, `wind_speed_10m_previous_day1`, `cloud_cover_previous_day1`) across both **Jan 1–15, 2026** (`360/360` hours) and **Dec 1–18, 2026** (`432/432` hours) for seven deterministic NWP models:
     - `ecmwf_ifs025`
     - `gfs_global`
     - `icon_global`
     - `gem_global`
     - `jma_seamless`
     - `meteofrance_arpege_world`
     - `ukmo_global_deterministic_10km`
   - **Limitation:** Previous Runs API provides fixed lead-day offsets (`_previous_day1`, `_previous_day2`), serving as a fixed-lead retrospective benchmark rather than a timestamped archive of exact model publication times. Coordinates snap to model grid cells (e.g. Churu `28.3042, 74.9672` -> grid `28.25, 75.0`, elevation `291.0 m`).

2. **Open-Meteo Historical Forecast API (`historical-forecast-api.open-meteo.com/v1/forecast`)**
   - Verified HTTP 200 continuous hourly series, but stitches early hours of consecutive model runs rather than isolating single pre-cutoff runs.

## 2. Independent Observed Weather Sources Investigated

1. **NOAA GHCN-Hourly (`GHCNh_INM00042xxx_2026.psv`)**
   - Verified public 2026 PSV station files spanning `2026-01-01` through `2026-12-16` for:
     - `INM00042170` **Churu** (`28.2500, 74.9167`, `291.0 m`) — `2,706` rows (3-hourly UTC synoptic: `00, 03, 06, 09, 12, 15, 18, 21 UTC`).
     - `INM00042249` **Sikar** (`27.6167, 75.1333`, `433.0 m`) — `2,185` rows (`03, 12 UTC`).
     - `INM00042174` **Pilani** (`28.3333, 75.5833`, `301.0 m`) — `2,181` rows (`03, 12 UTC`).
     - `INM00042165` **Bikaner** (`28.0000, 73.3000`, `224.0 m`) — `2,705` rows (3-hourly UTC).
     - `INM00042343` **Ajmer** (`26.4500, 74.6167`, `486.0 m`) — `2,703` rows (3-hourly UTC).
     - `INM00042354` **Dholpur** (`26.6667, 77.8333`, `176.0 m`) — `1,044` rows (`2026-01-01` to `2026-02-13` only).
   - **Limitations:** Contains instantaneous synoptic observations and `REM=SYN004BUFR` (not raw Section 3 `Tmin`). `INM00042258` (Bharatpur), `INM00042255` (Alwar), and `INU00042348` (Jaipur) had no 2026 GHCNh PSV at the probed URLs. `INM00042471` (`FATEHPUR`) is Fatehpur, Uttar Pradesh (`25.93N, 80.83E`), not Fatehpur (Sikar).

2. **Ogimet WMO SYNOP (`www.ogimet.com/cgi-bin/getsynop`)**
   - Verified public HTTP 200 raw `AAXX` SYNOP bulletins for `42170` Churu, `42249` Sikar, `42174` Pilani, `42255` Alwar, `42165` Bikaner, `42348` Jaipur, and `42339` Jodhpur across Dec 2026 and Jan 2026 (including Section 3 `2sTTT` minimum-temperature groups at `03:00 UTC`).
   - **Limitations:** Rate-limits rapid consecutive requests (`>= 1.5–2 s` spacing required); `42258` Bharatpur and `42260` Agra returned `0` reports in Dec 2026.

3. **NOAA ISD (`isd-history.csv` / `global-hourly` / `global-summary-of-the-day`)**
   - Legacy ISD ends in August 2025 (`end=20250824`); 2026 API queries returned `0` rows (`[]`).

4. **IMD Public Endpoints**
   - `city.imd.gov.in/api/cityweather.php` and `mausam.imd.gov.in/api/current_wx_api.php` returned `401 Unauthorized`; `aws.imd.gov.in:8091` failed/timed out.
   - `https://mausam.imd.gov.in/imd_latest/contents/Todaysweather_mc.php?id=8` returned HTTP 200 with daily Max/Min/RH observations including Bharatpur, Churu, Nagaur, Pilani, and Sikar, but serves only current-day bulletins rather than a historical archive.

## 3. Timezone & Station Caveats Established for Phase 1B

- **03:00 UTC = 08:30 IST**, which falls *outside* the `18:00–08:00 IST` overnight window (`12:30 UTC` day `D-1` to `02:30 UTC` day `D`). Instantaneous `03:00 UTC` observations must not be treated as inside the overnight window.
- Stevenson-screen station air temperature (`~1.5–2 m`) does not measure ground-level crop frost (`pala`), and distant stations cannot substitute for a target village's local microclimate.
