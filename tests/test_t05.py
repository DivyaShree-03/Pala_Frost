"""T05 automated tests: SQLite alert persistence, duplicate prevention, and LIVE/REPLAY/TEST isolation."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import create_app  # noqa: E402
from app.weather.alerts import (  # noqa: E402
    create_test_fixture_alert,
    list_alerts,
    mark_alert_read,
    record_alert_from_assessment,
)
from app.weather.assessment import (  # noqa: E402
    assess_night_forecast,
    expected_full_night_utc_timestamps,
)
from app.weather.ingestion import ForecastPoint  # noqa: E402
from app.weather.stations import CHURU_STATION, FORECAST_MODELS  # noqa: E402
from app.weather.store import save_forecast_points, save_observation_points  # noqa: E402


def _make_full_night_points(
    *,
    target_date: date,
    model_mins: dict[str, float],
    fetched_at_utc: str,
) -> list[ForecastPoint]:
    full_hours = expected_full_night_utc_timestamps(target_date)
    pts: list[ForecastPoint] = []
    for m in FORECAST_MODELS:
        base_min = model_mins[m.model_id]
        for idx, ts in enumerate(full_hours):
            pts.append(
                ForecastPoint(
                    station_id=CHURU_STATION.station_id,
                    model_id=m.model_id,
                    regime="live_forecast",
                    valid_time_utc=ts,
                    temperature_c=base_min + abs(idx - 11) * 0.4,
                    init_time_utc="2026-01-11T00:00:00Z",
                    assumed_available_utc="2026-01-11T06:00:00Z",
                    lead_hours=15.0,
                    fetched_at_utc=fetched_at_utc,
                    source_url="fixture://t05",
                    grid_lat=CHURU_STATION.latitude,
                    grid_lon=CHURU_STATION.longitude,
                    grid_elevation_m=CHURU_STATION.elevation_m,
                )
            )
    return pts


class T05AlertInboxTests(unittest.TestCase):
    def test_persistence_across_restart_dedup_and_mode_isolation(self) -> None:
        d = date(2026, 1, 12)
        now = datetime(2026, 1, 11, 12, 0, tzinfo=timezone.utc)
        fetched = "2026-01-11T10:00:00Z"
        jan12_mins = {
            "ecmwf_ifs025": 2.2,
            "gfs_global": 7.0,
            "icon_global": 6.9,
            "jma_seamless": -2.3,
            "gem_global": -1.6,
            "meteofrance_arpege_world": 5.3,
            "ukmo_global_deterministic_10km": 3.4,
        }
        pts = _make_full_night_points(target_date=d, model_mins=jan12_mins, fetched_at_utc=fetched)

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "alerts.sqlite3"

            # 1. REPLAY mode creates explicitly non-actionable historical alert & prevents duplicates
            replay_assess = assess_night_forecast(
                station=CHURU_STATION,
                validation_status="preliminary_temp_only",
                target_night_date=d,
                forecast_points=pts,
                data_mode="REPLAY",
                reference_now_utc=now,
            )
            out1 = record_alert_from_assessment(db, replay_assess, source_reference="Phase1B Jan12")
            out2 = record_alert_from_assessment(db, replay_assess, source_reference="Phase1B Jan12")
            self.assertTrue(out1.created)
            self.assertFalse(out1.deduplicated)
            self.assertIsNotNone(out1.alert)
            assert out1.alert is not None
            self.assertFalse(out1.alert.actionable)
            self.assertEqual(out1.alert.data_mode, "REPLAY")
            self.assertIn("HISTORICAL REPLAY", out1.alert.headline)
            self.assertFalse(out2.created)
            self.assertTrue(out2.deduplicated)
            self.assertEqual(out2.alert.alert_id, out1.alert.alert_id)  # type: ignore[union-attr]

            # 2. TEST mode creates explicitly non-actionable test fixture & prevents duplicates
            t1 = create_test_fixture_alert(
                db,
                location_id=CHURU_STATION.station_id,
                location_name=CHURU_STATION.name,
                night_date="2026-12-20",
                night_window_ist="2026-12-19 18:00 IST – 2026-12-20 08:00 IST",
                night_window_start_utc="2026-12-19T12:30:00Z",
                night_window_end_utc="2026-12-20T02:30:00Z",
            )
            t2 = create_test_fixture_alert(
                db,
                location_id=CHURU_STATION.station_id,
                location_name=CHURU_STATION.name,
                night_date="2026-12-20",
                night_window_ist="2026-12-19 18:00 IST – 2026-12-20 08:00 IST",
                night_window_start_utc="2026-12-19T12:30:00Z",
                night_window_end_utc="2026-12-20T02:30:00Z",
            )
            self.assertTrue(t1.created)
            self.assertFalse(t2.created)
            self.assertTrue(t2.deduplicated)
            assert t1.alert is not None
            self.assertFalse(t1.alert.actionable)
            self.assertEqual(t1.alert.data_mode, "TEST")

            # 3. Mode isolation: LIVE inbox must be completely empty!
            self.assertEqual(len(list_alerts(db, mode="LIVE")), 0)
            self.assertEqual(len(list_alerts(db, mode="REPLAY")), 1)
            self.assertEqual(len(list_alerts(db, mode="TEST")), 1)

            # 4. Stale / uncertain / unvalidated LIVE assessments never generate actionable live alerts
            for bad_mode_assess in (
                assess_night_forecast(
                    station=CHURU_STATION,
                    validation_status="preliminary_temp_only",
                    target_night_date=d,
                    forecast_points=[],  # missing
                    data_mode="LIVE",
                    reference_now_utc=now,
                ),
                assess_night_forecast(
                    station=CHURU_STATION,
                    validation_status="preliminary_temp_only",
                    target_night_date=d,
                    forecast_points=pts,  # uncertain disagreement
                    data_mode="LIVE",
                    reference_now_utc=now,
                ),
                assess_night_forecast(
                    station=CHURU_STATION,
                    validation_status="preliminary_temp_only",
                    target_night_date=d,
                    forecast_points=_make_full_night_points(
                        target_date=d,
                        model_mins={m.model_id: 2.5 for m in FORECAST_MODELS},
                        fetched_at_utc=fetched,
                    ),
                    data_mode="LIVE",
                    reference_now_utc=now,
                    is_validated_for_live_alerts=False,  # unvalidated T06
                ),
            ):
                rejected = record_alert_from_assessment(db, bad_mode_assess, source_reference="live")
                self.assertFalse(rejected.created)
                self.assertIsNone(rejected.alert)
                self.assertIsNotNone(rejected.rejection_reason)
            self.assertEqual(len(list_alerts(db, mode="LIVE")), 0)

            # 5. Read state persists across fresh read / simulated restart
            updated = mark_alert_read(db, out1.alert.alert_id, is_read=True)
            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertTrue(updated.is_read)
            reloaded = list_alerts(db, mode="REPLAY")
            self.assertTrue(reloaded[0].is_read)

    def test_api_historical_demo_and_restart_persistence(self) -> None:
        from app.weather.ingestion import ObservationPoint

        d = date(2026, 1, 12)
        jan12_mins = {
            "ecmwf_ifs025": 2.2,
            "gfs_global": 7.0,
            "icon_global": 6.9,
            "jma_seamless": -2.3,
            "gem_global": -1.6,
            "meteofrance_arpege_world": 5.3,
            "ukmo_global_deterministic_10km": 3.4,
        }
        pts = _make_full_night_points(
            target_date=d,
            model_mins=jan12_mins,
            fetched_at_utc="2026-01-11T10:00:00Z",
        )
        # Re-tag as previous_runs_day1 as stored by Phase 1B
        prev_pts = [
            ForecastPoint(
                station_id=p.station_id,
                model_id=p.model_id,
                regime="previous_runs_day1",
                valid_time_utc=p.valid_time_utc,
                temperature_c=p.temperature_c,
                init_time_utc=None,
                assumed_available_utc=None,
                lead_hours=None,
                fetched_at_utc=p.fetched_at_utc,
                source_url=p.source_url,
                grid_lat=p.grid_lat,
                grid_lon=p.grid_lon,
                grid_elevation_m=p.grid_elevation_m,
            )
            for p in pts
        ]
        obs_pts = [
            ObservationPoint(
                station_id=CHURU_STATION.station_id,
                source="noaa_ghcnh",
                observed_at_utc="2026-01-12T00:00:00Z",
                temperature_c=2.0,
                reported_tmin_c=None,
                tmin_period_note=None,
                quality_code="1",
                report_type="FM12",
                station_lat=CHURU_STATION.latitude,
                station_lon=CHURU_STATION.longitude,
                fetched_at_utc="2026-12-19T17:00:00Z",
                source_url="fixture://ghcnh",
            )
        ]

        with tempfile.TemporaryDirectory() as tmp:
            app_db = Path(tmp) / "app.sqlite3"
            p1b_db = Path(tmp) / "p1b.sqlite3"
            save_forecast_points(p1b_db, prev_pts)
            save_observation_points(p1b_db, obs_pts)

            old_app_db = os.environ.get("PALA_DB_PATH")
            old_p1b_db = os.environ.get("PALA_PHASE1B_DB_PATH")
            os.environ["PALA_DB_PATH"] = str(app_db)
            os.environ["PALA_PHASE1B_DB_PATH"] = str(p1b_db)
            try:
                client1 = TestClient(create_app())
                locs = client1.get("/api/locations")
                self.assertEqual(locs.status_code, 200)
                self.assertEqual(len(locs.json()["locations"]), 6)

                demo1 = client1.get("/api/assessment/churu/historical-demo")
                self.assertEqual(demo1.status_code, 200)
                self.assertEqual(demo1.json()["assessment"]["state"], "COLD_SIGNAL_WITH_DISAGREEMENT")
                self.assertTrue(demo1.json()["alert_outcome"]["created"])

                # Second hit deduplicates
                demo2 = client1.get("/api/assessment/churu/historical-demo")
                self.assertFalse(demo2.json()["alert_outcome"]["created"])
                self.assertTrue(demo2.json()["alert_outcome"]["deduplicated"])

                # Test fixture creation & persistence across a brand new app instance (restart)
                tf = client1.post("/api/alerts/test-fixture")
                self.assertEqual(tf.status_code, 200)
                self.assertTrue(tf.json()["created"])

                client2 = TestClient(create_app())
                live_alerts = client2.get("/api/alerts?mode=LIVE").json()
                replay_alerts = client2.get("/api/alerts?mode=REPLAY").json()
                test_alerts = client2.get("/api/alerts?mode=TEST").json()
                self.assertEqual(live_alerts["count"], 0)
                self.assertEqual(replay_alerts["count"], 1)
                self.assertEqual(test_alerts["count"], 1)
                self.assertFalse(replay_alerts["alerts"][0]["actionable"])
                self.assertFalse(test_alerts["alerts"][0]["actionable"])
            finally:
                if old_app_db is None:
                    os.environ.pop("PALA_DB_PATH", None)
                else:
                    os.environ["PALA_DB_PATH"] = old_app_db
                if old_p1b_db is None:
                    os.environ.pop("PALA_PHASE1B_DB_PATH", None)
                else:
                    os.environ["PALA_PHASE1B_DB_PATH"] = old_p1b_db

    def test_atomic_concurrent_alert_deduplication(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "concurrent.sqlite3"

            def worker(_i: int) -> tuple[bool, bool, str]:
                out = create_test_fixture_alert(
                    db,
                    location_id=CHURU_STATION.station_id,
                    location_name=CHURU_STATION.name,
                    night_date="2026-12-20",
                    night_window_ist="2026-12-19 18:00 IST – 2026-12-20 08:00 IST",
                    night_window_start_utc="2026-12-19T12:30:00Z",
                    night_window_end_utc="2026-12-20T02:30:00Z",
                )
                assert out.alert is not None
                return out.created, out.deduplicated, out.alert.alert_id

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(worker, range(8)))

            created_count = sum(1 for c, _, _ in results if c)
            dedup_count = sum(1 for _, d, _ in results if d)
            ids = {aid for _, _, aid in results}
            self.assertEqual(created_count, 1)
            self.assertEqual(dedup_count, 7)
            self.assertEqual(len(ids), 1)
            self.assertEqual(len(list_alerts(db, mode="TEST")), 1)


if __name__ == "__main__":
    unittest.main()
