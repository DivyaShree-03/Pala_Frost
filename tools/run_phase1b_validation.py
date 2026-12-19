"""Execute Phase 1B real weather ingestion (T03) and Churu WMO 42170 validation (T06)."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.weather.ingestion import (  # noqa: E402
    WeatherIngestionError,
    fetch_noaa_ghcnh_year,
    fetch_ogimet_synop,
    fetch_open_meteo_live_forecast,
    fetch_open_meteo_previous_runs_day1,
    fetch_open_meteo_single_run,
)
from app.weather.stations import CHURU_STATION, FORECAST_MODELS  # noqa: E402
from app.weather.store import (  # noqa: E402
    load_forecast_map,
    load_forecast_points,
    load_observation_map,
    save_forecast_points,
    save_observation_points,
)
from app.weather.validation import ValidationReport, evaluate_regime  # noqa: E402


def _report_to_markdown(
    jan_report: ValidationReport,
    dec_report: ValidationReport,
    ogimet_cross_check: list[dict],
) -> str:
    lines: list[str] = [
        "# Phase 1B — Churu (WMO 42170) Scientific Forecast Validation Report",
        "",
        f"Station: `{CHURU_STATION.name}` (`WMO {CHURU_STATION.wmo_id}` / `GHCNh {CHURU_STATION.ghcnh_id}`, lat `{CHURU_STATION.latitude}`, lon `{CHURU_STATION.longitude}`, elev `{CHURU_STATION.elevation_m} m`)",
        f"Window: `{jan_report.night_window_ist}`",
        f"Hours matched: `{jan_report.sampled_utc_hours_note}`",
        f"Threshold note: `{jan_report.threshold_disclosure}`",
        "",
    ]

    for rep in (dec_report, jan_report):
        lines += [
            f"## {rep.regime_label} (`{rep.regime}`)",
            "",
            f"- Attempted nights: `{rep.attempted_nights}` | Valid matched nights: `{rep.valid_nights}` | Excluded: `{len(rep.excluded_nights)}`",
            f"- Inter-model disagreement (overnight min spread across 7 models): mean range `{rep.mean_model_spread_range_c:.2f} °C`, max range `{rep.max_model_spread_range_c:.2f} °C`, mean stdev `{rep.mean_model_spread_stdev_c:.2f} °C`",
            f"- Strongest model (lowest MAE): **{rep.strongest_model_mae}** | Weakest model (highest MAE): **{rep.weakest_model_mae}**",
            "",
            "| Strategy | N | MAE (°C) | RMSE (°C) | Bias (°C) | Max Abs Err (°C) | Obs <=5°C | Pred <=5°C | Hits | Misses | False Pos |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for m in rep.metrics:
            lines.append(
                f"| {m.display_name} | {m.n_valid_nights} | {m.mae_c:.3f} | {m.rmse_c:.3f} | "
                f"{m.bias_c:+.3f} | {m.max_abs_error_c:.3f} | {m.obs_le_5c} | {m.pred_le_5c} | "
                f"{m.cold_hits_le_5c} | {m.cold_misses_le_5c} | {m.cold_false_positives_le_5c} |"
            )
        if rep.excluded_nights:
            lines += ["", "**Excluded nights:**"]
            for ex in rep.excluded_nights:
                lines.append(f"- `{ex.night_date}`: {', '.join(ex.reasons)}")

        lines += [
            "",
            f"### Per-Night Comparison Table — {rep.regime_label} (Ensemble Median + Coldest/Representative Nights)",
            "",
            "| Date | Station | Observed temperature (°C) | Predicted temperature (°C) | Model | Absolute error (°C) | Forecast lead time |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in rep.rows:
            abs_err = abs(row.ensemble_median_c - row.observed_sampled_min_c)
            lines.append(
                f"| {row.night_date} | {CHURU_STATION.name} ({CHURU_STATION.wmo_id}) | "
                f"{row.observed_sampled_min_c:.1f} | {row.ensemble_median_c:.2f} | "
                f"Ensemble Median (7 models) | {abs_err:.2f} | {row.lead_hours_label} |"
            )
        lines.append("")

    if ogimet_cross_check:
        lines += [
            "## Separate Ogimet SYNOP 03:00 UTC (08:30 IST) Overnight Tmin Cross-Check",
            "",
            "Note: WMO Section 3 `2sTTT` at `03:00 UTC` (`08:30 IST`) ends 30 min after `08:00 IST` and is NOT included in the primary `18:00-08:00 IST` sampled-hour metrics above.",
            "",
            "| Date | GHCNh 4-hr Sampled Min (°C) | Ogimet 03Z `2sTTT` Reported Tmin (°C) | Diff (Sampled - 03Z) |",
            "|---|---|---|---|",
        ]
        for item in ogimet_cross_check:
            diff = item["ghcnh_sampled_min_c"] - item["ogimet_03z_tmin_c"]
            lines.append(
                f"| {item['date']} | {item['ghcnh_sampled_min_c']:.1f} | {item['ogimet_03z_tmin_c']:.1f} | {diff:+.1f} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    evidence_dir = ROOT / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    db_path = evidence_dir / "phase1b_churu.sqlite3"

    print("1. Fetching NOAA GHCNh 2026 observations for Churu (INM00042170)...")
    ghcnh_obs = fetch_noaa_ghcnh_year(CHURU_STATION, 2026)
    save_observation_points(db_path, ghcnh_obs)
    print(f"   Saved {len(ghcnh_obs)} GHCNh rows.")

    print("2. Fetching Ogimet SYNOP 03Z Tmin cross-check for Churu (42170)...")
    ogimet_all = []
    for label, b_dt, e_dt in [
        ("Jan2026", datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc), datetime(2026, 2, 1, 6, 0, tzinfo=timezone.utc)),
        ("Dec2026", datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc), datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)),
    ]:
        try:
            pts = fetch_ogimet_synop(CHURU_STATION, b_dt, e_dt, polite_delay_s=2.0)
            ogimet_all.extend(pts)
            print(f"   Ogimet {label}: {len(pts)} reports.")
        except WeatherIngestionError as exc:
            print(f"   Ogimet {label} warning: {exc}")
    if ogimet_all:
        save_observation_points(db_path, ogimet_all)

    print("3. Fetching live Open-Meteo forecast sample (T03 provenance check)...")
    live_sample = fetch_open_meteo_live_forecast(CHURU_STATION, "ecmwf_ifs025", forecast_days=2)
    save_forecast_points(db_path, live_sample)
    print(f"   Saved {len(live_sample)} live forecast hours.")

    print("4. Fetching January 2026 Previous Runs (_previous_day1) for 7 models...")
    jan_fc_total = 0
    for m in FORECAST_MODELS:
        pts = fetch_open_meteo_previous_runs_day1(
            CHURU_STATION, m.model_id, date(2026, 1, 1), date(2026, 1, 31)
        )
        jan_fc_total += save_forecast_points(db_path, pts)
    print(f"   Saved {jan_fc_total} Jan Previous Runs points.")

    print("5. Fetching December 2026 Single Runs (00:00 UTC init on D-1) for 7 models...")
    dec_dates = [date(2026, 12, d) for d in range(2, 17)]
    dec_fc_total = 0
    dec_fetch_failures: list[dict[str, str]] = []
    for d in dec_dates:
        run_init = datetime(d.year, d.month, d.day, 0, 0, tzinfo=timezone.utc) - timedelta(days=1)
        for m in FORECAST_MODELS:
            try:
                pts = fetch_open_meteo_single_run(CHURU_STATION, m.model_id, run_init, forecast_days=2)
                dec_fc_total += save_forecast_points(db_path, pts)
                if not pts:
                    dec_fetch_failures.append(
                        {"night_date": d.isoformat(), "model_id": m.model_id, "error": "Empty non-null hourly series"}
                    )
            except WeatherIngestionError as exc:
                dec_fetch_failures.append(
                    {"night_date": d.isoformat(), "model_id": m.model_id, "error": str(exc)}
                )
    print(f"   Saved {dec_fc_total} Dec Single Runs points ({len(dec_fetch_failures)} fetch/empty notices).")

    print("6. Evaluating from SQLite store (verifying deterministic reproducibility)...")
    obs_ghcnh = load_observation_map(db_path, CHURU_STATION.station_id, "noaa_ghcnh")
    obs_ogimet = load_observation_map(db_path, CHURU_STATION.station_id, "ogimet_synop")
    fc_prev = load_forecast_map(db_path, CHURU_STATION.station_id, "previous_runs_day1")
    fc_single = {
        (p.model_id, p.init_time_utc or "", p.valid_time_utc): p
        for p in load_forecast_points(db_path, CHURU_STATION.station_id, "single_run")
    }

    jan_dates = [date(2026, 1, d) for d in range(2, 32)]
    jan_r1 = evaluate_regime(
        station=CHURU_STATION,
        regime="previous_runs_day1",
        regime_label="January 2026 Fixed-Lead Retrospective Benchmark (Previous Runs day1)",
        night_dates=jan_dates,
        forecast_map=fc_prev,
        obs_by_ts=obs_ghcnh,
    )
    jan_r2 = evaluate_regime(
        station=CHURU_STATION,
        regime="previous_runs_day1",
        regime_label="January 2026 Fixed-Lead Retrospective Benchmark (Previous Runs day1)",
        night_dates=jan_dates,
        forecast_map=fc_prev,
        obs_by_ts=obs_ghcnh,
    )
    assert jan_r1 == jan_r2, "January validation was not deterministic!"

    dec_r1 = evaluate_regime(
        station=CHURU_STATION,
        regime="single_run",
        regime_label="December 2026 Pre-Night Forecast Evaluation (Single Runs 00:00 UTC)",
        night_dates=dec_dates,
        forecast_map=fc_single,
        obs_by_ts=obs_ghcnh,
    )
    dec_r2 = evaluate_regime(
        station=CHURU_STATION,
        regime="single_run",
        regime_label="December 2026 Pre-Night Forecast Evaluation (Single Runs 00:00 UTC)",
        night_dates=dec_dates,
        forecast_map=fc_single,
        obs_by_ts=obs_ghcnh,
    )
    assert dec_r1 == dec_r2, "December validation was not deterministic!"

    # Separate Ogimet 03:00 UTC cross-check on valid rows
    ogimet_cross: list[dict] = []
    for row in list(jan_r1.rows) + list(dec_r1.rows):
        d = date.fromisoformat(row.night_date)
        ts_03z = datetime(d.year, d.month, d.day, 3, 0, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        og = obs_ogimet.get(ts_03z)
        if og and og.reported_tmin_c is not None:
            ogimet_cross.append(
                {
                    "date": row.night_date,
                    "ghcnh_sampled_min_c": row.observed_sampled_min_c,
                    "ogimet_03z_tmin_c": og.reported_tmin_c,
                }
            )

    t03_evidence = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "station": asdict(CHURU_STATION),
        "live_forecast_sample": [asdict(p) for p in live_sample[:12]],
        "ghcnh_rows_saved": len(ghcnh_obs),
        "ogimet_rows_saved": len(ogimet_all),
        "sqlite_db": "evidence/phase1b_churu.sqlite3",
    }
    (evidence_dir / "t03_evidence.json").write_text(json.dumps(t03_evidence, indent=2) + "\n", encoding="utf-8")

    t06_json = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "station": asdict(CHURU_STATION),
        "reproducible_verified": True,
        "december_single_run_fetch_notices": dec_fetch_failures,
        "december_single_runs": asdict(dec_r1),
        "january_previous_runs_benchmark": asdict(jan_r1),
        "ogimet_03z_separate_crosscheck": ogimet_cross,
    }
    (evidence_dir / "t06_validation_report.json").write_text(json.dumps(t06_json, indent=2) + "\n", encoding="utf-8")
    (evidence_dir / "t06_validation_report.md").write_text(
        _report_to_markdown(jan_r1, dec_r1, ogimet_cross), encoding="utf-8"
    )
    print(f"Done. Dec valid={dec_r1.valid_nights}/{dec_r1.attempted_nights}, Jan valid={jan_r1.valid_nights}/{jan_r1.attempted_nights}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
