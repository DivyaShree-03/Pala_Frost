"""T04 automated tests: deterministic assessment, disagreement, stale/missing handling, and window separation."""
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

from app.weather.assessment import (  # noqa: E402
    assess_night_forecast,
    expected_full_night_utc_timestamps,
)
from app.weather.ingestion import ForecastPoint  # noqa: E402
from app.weather.stations import CHURU_STATION, FORECAST_MODELS  # noqa: E402


def _make_full_night_points(
    *,
    target_date: date,
    model_mins: dict[str, float],
    fetched_at_utc: str,
    full_window_only_colder_at_02z: dict[str, float] | None = None,
    omit_hour: tuple[str, str] | None = None,
    corrupt_temp: tuple[str, str] | None = None,
) -> list[ForecastPoint]:
    full_hours = expected_full_night_utc_timestamps(target_date)
    pts: list[ForecastPoint] = []
    for m in FORECAST_MODELS:
        base_min = model_mins[m.model_id]
        for idx, ts in enumerate(full_hours):
            if omit_hour == (m.model_id, ts):
                continue
            # Make 00:00Z (idx=11) equal base_min, and optionally 02:00Z (idx=13, 07:30 IST) colder
            if corrupt_temp == (m.model_id, ts):
                temp = math.nan
            elif full_window_only_colder_at_02z and ts.endswith("02:00:00Z") and m.model_id in full_window_only_colder_at_02z:
                temp = full_window_only_colder_at_02z[m.model_id]
            else:
                temp = base_min + abs(idx - 11) * 0.4
            pts.append(
                ForecastPoint(
                    station_id=CHURU_STATION.station_id,
                    model_id=m.model_id,
                    regime="live_forecast",
                    valid_time_utc=ts,
                    temperature_c=temp,
                    init_time_utc="2026-01-11T00:00:00Z",
                    assumed_available_utc="2026-01-11T06:00:00Z",
                    lead_hours=15.0,
                    fetched_at_utc=fetched_at_utc,
                    source_url="fixture://t04",
                    grid_lat=CHURU_STATION.latitude,
                    grid_lon=CHURU_STATION.longitude,
                    grid_elevation_m=CHURU_STATION.elevation_m,
                )
            )
    return pts


class T04AssessmentTests(unittest.TestCase):
    def test_deterministic_all_states_and_never_minimal_uncertainty(self) -> None:
        d = date(2026, 1, 12)
        now = datetime(2026, 1, 11, 12, 0, tzinfo=timezone.utc)
        fetched = "2026-01-11T10:00:00Z"

        # 1. Strong cold agreement (all <= 5.0 C)
        cold_all = {m.model_id: 3.0 for m in FORECAST_MODELS}
        pts1 = _make_full_night_points(target_date=d, model_mins=cold_all, fetched_at_utc=fetched)
        r1a = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts1,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        r1b = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts1,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r1a, r1b)
        self.assertEqual(r1a.state, "COLD_SIGNAL_STRONG_AGREEMENT")
        self.assertIn(r1a.uncertainty_level, ("MODERATE", "ELEVATED", "HIGH"))

        # 2. Cold signal retained during model disagreement (Churu Jan 12 pattern)
        jan12_mins = {
            "ecmwf_ifs025": 2.2,
            "gfs_global": 7.0,
            "icon_global": 6.9,
            "jma_seamless": -2.3,
            "gem_global": -1.6,
            "meteofrance_arpege_world": 5.3,
            "ukmo_global_deterministic_10km": 3.4,
        }
        pts2 = _make_full_night_points(target_date=d, model_mins=jan12_mins, fetched_at_utc=fetched)
        r2 = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts2,
            data_mode="REPLAY",
            reference_now_utc=now,
        )
        self.assertEqual(r2.state, "COLD_SIGNAL_WITH_DISAGREEMENT")
        self.assertEqual(r2.cold_signal, "COLD_SIGNAL_DETECTED")
        self.assertTrue(r2.models_cross_threshold)
        self.assertEqual(r2.uncertainty_level, "HIGH")
        self.assertEqual(r2.ecmwf_full_window_min_c, 2.2)

        # 3. Split models (ECMWF & median > 5C, one model <= 5C) -> possible cold + high uncertainty
        split_mins = {m.model_id: 7.2 for m in FORECAST_MODELS}
        split_mins["ukmo_global_deterministic_10km"] = 3.5
        pts3 = _make_full_night_points(target_date=d, model_mins=split_mins, fetched_at_utc=fetched)
        r3 = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts3,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r3.state, "POSSIBLE_COLD_SPLIT_MODELS")
        self.assertEqual(r3.uncertainty_level, "HIGH")

        # 4. All models above 5.0 C -> never claims frost impossible & never minimal uncertainty
        warm_mins = {m.model_id: 9.5 for m in FORECAST_MODELS}
        pts4 = _make_full_night_points(target_date=d, model_mins=warm_mins, fetched_at_utc=fetched)
        r4 = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts4,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r4.state, "NO_COLD_SIGNAL_ABOVE_5C")
        self.assertIn("not guaranteed", r4.uncertainty_note.lower())
        self.assertNotIn("probability", r4.disclosure.lower().replace("not a validated mustard frost threshold or calibrated frost probability", ""))
        self.assertEqual(r4.uncertainty_level, "MODERATE")

    def test_full_window_displayed_separately_from_four_hour_sampled_min(self) -> None:
        d = date(2026, 1, 12)
        now = datetime(2026, 1, 11, 12, 0, tzinfo=timezone.utc)
        mins = {m.model_id: 6.5 for m in FORECAST_MODELS}
        # Make 02:00 UTC (07:30 IST) colder (4.1 C) for ECMWF & others while 00:00Z is 6.5 C
        colder_02z = {m.model_id: 4.1 for m in FORECAST_MODELS}
        pts = _make_full_night_points(
            target_date=d,
            model_mins=mins,
            fetched_at_utc="2026-01-11T10:00:00Z",
            full_window_only_colder_at_02z=colder_02z,
        )
        res = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=pts,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(res.ecmwf_full_window_min_c, 4.1)
        self.assertEqual(res.ecmwf_sampled_4hr_min_c, 6.5)
        self.assertEqual(res.state, "COLD_SIGNAL_STRONG_AGREEMENT")

    def test_missing_stale_malformed_never_falsely_reassuring(self) -> None:
        d = date(2026, 1, 12)
        now = datetime(2026, 1, 12, 6, 0, tzinfo=timezone.utc)
        warm = {m.model_id: 11.0 for m in FORECAST_MODELS}

        # Stale LIVE forecast (24 h old > 12 h limit)
        stale_pts = _make_full_night_points(
            target_date=d, model_mins=warm, fetched_at_utc="2026-01-11T05:00:00Z"
        )
        r_stale = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=stale_pts,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r_stale.state, "INCOMPLETE_OR_STALE_FORECAST")
        self.assertFalse(r_stale.actionable_live_eligible)
        self.assertTrue(any("stale_forecast" in msg for msg in r_stale.missing_or_stale_reasons))

        # Missing single hour for one model
        fresh = (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        inc_pts = _make_full_night_points(
            target_date=d,
            model_mins=warm,
            fetched_at_utc=fresh,
            omit_hour=("ecmwf_ifs025", "2026-01-12T00:00:00Z"),
        )
        r_inc = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=inc_pts,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r_inc.state, "INCOMPLETE_OR_STALE_FORECAST")
        self.assertEqual(r_inc.uncertainty_level, "HIGH")

        # Malformed NaN temperature
        bad_pts = _make_full_night_points(
            target_date=d,
            model_mins=warm,
            fetched_at_utc=fresh,
            corrupt_temp=("gfs_global", "2026-01-12T00:00:00Z"),
        )
        r_bad = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=d,
            forecast_points=bad_pts,
            data_mode="LIVE",
            reference_now_utc=now,
        )
        self.assertEqual(r_bad.state, "INCOMPLETE_OR_STALE_FORECAST")
        self.assertTrue(any("non_finite_temp" in msg for msg in r_bad.missing_or_stale_reasons))


if __name__ == "__main__":
    unittest.main()
