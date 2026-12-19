"""T06 automated tests: leakage safety, comparison fairness, reproducibility, and metrics."""
from __future__ import annotations

import math
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.weather.ingestion import (  # noqa: E402
    ForecastPoint,
    ObservationPoint,
    expected_primary_observed_timestamps,
)
from app.weather.stations import CHURU_STATION, FORECAST_MODELS  # noqa: E402
from app.weather.validation import evaluate_regime  # noqa: E402


def _make_obs(ts_utc: str, temp_c: float | None) -> ObservationPoint:
    return ObservationPoint(
        station_id=CHURU_STATION.station_id,
        source="noaa_ghcnh",
        observed_at_utc=ts_utc,
        temperature_c=temp_c,
        reported_tmin_c=None,
        tmin_period_note=None,
        quality_code="1",
        report_type="FM12",
        station_lat=CHURU_STATION.latitude,
        station_lon=CHURU_STATION.longitude,
        fetched_at_utc="2026-12-19T00:00:00Z",
        source_url="fixture://obs",
    )


def _make_fc(
    model_id: str,
    regime: str,
    ts_utc: str,
    temp_c: float,
    init_dt: datetime | None,
    avail_dt: datetime | None,
) -> ForecastPoint:
    valid_dt = datetime.fromisoformat(ts_utc.replace("Z", "+00:00"))
    lead = round((valid_dt - init_dt).total_seconds() / 3600.0, 2) if init_dt else None
    return ForecastPoint(
        station_id=CHURU_STATION.station_id,
        model_id=model_id,
        regime=regime,
        valid_time_utc=ts_utc,
        temperature_c=temp_c,
        init_time_utc=init_dt.isoformat().replace("+00:00", "Z") if init_dt else None,
        assumed_available_utc=avail_dt.isoformat().replace("+00:00", "Z") if avail_dt else None,
        lead_hours=lead,
        fetched_at_utc="2026-12-19T00:00:00Z",
        source_url="fixture://fc",
        grid_lat=CHURU_STATION.latitude,
        grid_lon=CHURU_STATION.longitude,
        grid_elevation_m=CHURU_STATION.elevation_m,
    )


class T06ValidationTests(unittest.TestCase):
    def test_twelve_night_fair_comparison_metrics_and_reproducibility(self) -> None:
        model_ids = tuple(m.model_id for m in FORECAST_MODELS)
        # 13 consecutive nights (2026-12-03..15): Dec 3 provides prior night for Dec 4..15 (12 valid nights)
        all_dates = [date(2026, 12, d) for d in range(3, 16)]
        obs_by_ts: dict[str, ObservationPoint] = {}
        forecast_map: dict[tuple[str, str], ForecastPoint] = {}

        # Daily baseline mins: include cold nights <= 5.0 C on Dec 10 (4.0) and Dec 11 (4.5)
        obs_mins = [10.0, 9.0, 8.0, 7.0, 6.0, 5.5, 5.2, 4.0, 4.5, 6.5, 7.5, 8.5, 9.5]
        for d, tmin in zip(all_dates, obs_mins):
            hrs = expected_primary_observed_timestamps(d)
            for idx, ts in enumerate(hrs):
                # Coldest at 00:00 UTC (idx 3)
                obs_by_ts[ts] = _make_obs(ts, tmin + (3 - idx) * 2.0)
            # Explicitly inject a warmer/colder 03:00 UTC observation (08:30 IST) to verify exclusion
            ts_03z = datetime(d.year, d.month, d.day, 3, 0, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
            obs_by_ts[ts_03z] = _make_obs(ts_03z, -9.9)

            init_dt = datetime(d.year, d.month, d.day, 0, 0, tzinfo=timezone.utc) - timedelta(days=1)
            avail_dt = init_dt + timedelta(hours=5)
            # Model offsets: ecmwf exact (0.0), gfs +1.5 (misses <=5C!), icon -0.5, others spread [-1.0..+2.0]
            offsets = {
                "ecmwf_ifs025": 0.0,
                "gfs_global": 1.5,
                "icon_global": -0.5,
                "jma_seamless": 0.5,
                "gem_global": -1.0,
                "meteofrance_arpege_world": 2.0,
                "ukmo_global_deterministic_10km": 0.2,
            }
            for m_id in model_ids:
                for idx, ts in enumerate(hrs):
                    forecast_map[(m_id, ts)] = _make_fc(
                        m_id, "single_run", ts, tmin + offsets[m_id] + (3 - idx) * 2.0, init_dt, avail_dt
                    )

        target_dates = all_dates[1:]  # 12 nights with valid prior nights
        r1 = evaluate_regime(
            station=CHURU_STATION,
            regime="single_run",
            regime_label="December Single Runs",
            night_dates=target_dates,
            forecast_map=forecast_map,
            obs_by_ts=obs_by_ts,
        )
        r2 = evaluate_regime(
            station=CHURU_STATION,
            regime="single_run",
            regime_label="December Single Runs",
            night_dates=target_dates,
            forecast_map=forecast_map,
            obs_by_ts=obs_by_ts,
        )
        self.assertEqual(r1, r2)
        self.assertEqual(r1.valid_nights, 12)
        self.assertEqual(r1.excluded_nights, ())
        # 03:00 UTC (-9.9 C) must never leak into observed_sampled_min_c
        self.assertEqual(min(row.observed_sampled_min_c for row in r1.rows), 4.0)

        by_id = {m.strategy_id: m for m in r1.metrics}
        # Every strategy evaluated on exact same 12 nights
        self.assertTrue(all(m.n_valid_nights == 12 for m in r1.metrics))
        self.assertEqual(by_id["ecmwf_ifs025"].mae_c, 0.0)
        self.assertEqual(by_id["ecmwf_ifs025"].cold_hits_le_5c, 2)
        self.assertEqual(by_id["gfs_global"].mae_c, 1.5)
        self.assertEqual(by_id["gfs_global"].bias_c, 1.5)
        self.assertEqual(by_id["gfs_global"].cold_misses_le_5c, 2)
        # Median of [-1.0, -0.5, 0.0, 0.2, 0.5, 1.5, 2.0] is 0.2
        self.assertAlmostEqual(by_id["ensemble_median"].mae_c, 0.2, places=3)
        self.assertEqual(r1.strongest_model_mae, "ECMWF IFS")
        self.assertEqual(r1.weakest_model_mae, "Météo-France ARPEGE")
        self.assertAlmostEqual(r1.mean_model_spread_range_c, 3.0, places=3)

    def test_leakage_cutoff_and_incomplete_sample_exclusion(self) -> None:
        model_ids = tuple(m.model_id for m in FORECAST_MODELS)
        d0 = date(2026, 12, 9)
        d1 = date(2026, 12, 10)  # valid
        d2 = date(2026, 12, 11)  # leakage violation (12:00 UTC init -> available 18:00 UTC >= 12:30 UTC cutoff)
        d3 = date(2026, 12, 12)  # missing one model hour

        obs_by_ts: dict[str, ObservationPoint] = {}
        forecast_map: dict[tuple[str, str], ForecastPoint] = {}
        for d in (d0, d1, d2, d3):
            for ts in expected_primary_observed_timestamps(d):
                obs_by_ts[ts] = _make_obs(ts, 8.0)

        for d, init_hour in ((d1, 0), (d2, 12), (d3, 0)):
            init_dt = datetime(d.year, d.month, d.day, init_hour, 0, tzinfo=timezone.utc) - timedelta(days=1)
            avail_dt = init_dt + timedelta(hours=6)
            for m_id in model_ids:
                for ts in expected_primary_observed_timestamps(d):
                    if d == d3 and m_id == "ukmo_global_deterministic_10km" and ts.endswith("00:00:00Z"):
                        continue  # omit one forecast hour
                    forecast_map[(m_id, ts)] = _make_fc(m_id, "single_run", ts, 8.5, init_dt, avail_dt)

        report = evaluate_regime(
            station=CHURU_STATION,
            regime="single_run",
            regime_label="Integrity Test",
            night_dates=[d1, d2, d3],
            forecast_map=forecast_map,
            obs_by_ts=obs_by_ts,
        )
        self.assertEqual(report.attempted_nights, 3)
        self.assertEqual(report.valid_nights, 1)
        excl = {e.night_date: e.reasons for e in report.excluded_nights}
        self.assertIn("2026-12-11", excl)
        self.assertTrue(any(r.startswith("after_decision_cutoff:") for r in excl["2026-12-11"]))
        self.assertIn("2026-12-12", excl)
        self.assertTrue(any(r.startswith("missing_forecast:ukmo_global_deterministic_10km:") for r in excl["2026-12-12"]))

    def test_consecutive_single_runs_in_sqlite_do_not_overwrite_each_other(self) -> None:
        import tempfile
        from app.weather.store import load_forecast_points, save_forecast_points

        model_ids = tuple(m.model_id for m in FORECAST_MODELS)
        d_prev = date(2026, 12, 9)
        d_target = date(2026, 12, 10)
        d_next = date(2026, 12, 11)
        obs_by_ts: dict[str, ObservationPoint] = {}
        for d in (d_prev, d_target):
            for ts in expected_primary_observed_timestamps(d):
                obs_by_ts[ts] = _make_obs(ts, 7.0)

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "runs.sqlite3"
            # Run 1: D-1 00Z init covers D 00Z at 24h lead
            init_1 = datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)
            avail_1 = init_1 + timedelta(hours=5)
            # Run 2: D 00Z init covers D 00Z at 0h lead (must NOT overwrite Run 1!)
            init_2 = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
            avail_2 = init_2 + timedelta(hours=5)
            pts: list[ForecastPoint] = []
            for m_id in model_ids:
                for ts in expected_primary_observed_timestamps(d_target):
                    pts.append(_make_fc(m_id, "single_run", ts, 7.5, init_1, avail_1))
                pts.append(_make_fc(m_id, "single_run", "2026-12-10T00:00:00Z", 99.0, init_2, avail_2))
            save_forecast_points(db, pts)
            idx = {
                (p.model_id, p.init_time_utc or "", p.valid_time_utc): p
                for p in load_forecast_points(db, CHURU_STATION.station_id, "single_run")
            }
            rep = evaluate_regime(
                station=CHURU_STATION,
                regime="single_run",
                regime_label="Non-overwrite Test",
                night_dates=[d_target],
                forecast_map=idx,
                obs_by_ts=obs_by_ts,
            )
            self.assertEqual(rep.valid_nights, 1)
            self.assertEqual(rep.rows[0].ensemble_median_c, 7.5)
            self.assertNotEqual(d_next, d_target)


if __name__ == "__main__":
    unittest.main()
