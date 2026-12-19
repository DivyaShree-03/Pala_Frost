"""T03 automated tests: weather & observation ingestion, provenance, windowing, and failure handling."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.weather.ingestion import (  # noqa: E402
    WeatherIngestionError,
    decision_cutoff_utc,
    expected_primary_observed_timestamps,
    fetch_open_meteo_live_forecast,
    fetch_open_meteo_previous_runs_day1,
    fetch_open_meteo_single_run,
    is_in_primary_night_window,
    night_utc_bounds,
    parse_ghcnh_psv,
    parse_ogimet_synop,
    parse_open_meteo_hourly_payload,
)
from app.weather.stations import CHURU_STATION  # noqa: E402
from app.weather.store import (  # noqa: E402
    load_forecast_map,
    load_observation_map,
    save_forecast_points,
    save_observation_points,
)


class T03IngestionTests(unittest.TestCase):
    def test_night_window_bounds_and_03z_excluded(self) -> None:
        target = date(2026, 1, 12)
        start_utc, end_utc = night_utc_bounds(target)
        self.assertEqual(start_utc, datetime(2026, 1, 11, 12, 30, tzinfo=timezone.utc))
        self.assertEqual(end_utc, datetime(2026, 1, 12, 2, 30, tzinfo=timezone.utc))
        self.assertEqual(decision_cutoff_utc(target), start_utc)

        # Inside 18:00-08:00 IST: 15Z, 18Z, 21Z (D-1) and 00Z (D)
        for ts in expected_primary_observed_timestamps(target):
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            self.assertTrue(is_in_primary_night_window(dt, target))

        # Outside window: 12:00 UTC (17:30 IST) and 03:00 UTC (08:30 IST)
        self.assertFalse(is_in_primary_night_window(datetime(2026, 1, 11, 12, 0, tzinfo=timezone.utc), target))
        self.assertFalse(is_in_primary_night_window(datetime(2026, 1, 12, 3, 0, tzinfo=timezone.utc), target))

    def test_open_meteo_single_run_and_previous_runs_provenance(self) -> None:
        sample_single = json.dumps(
            {
                "latitude": 28.25,
                "longitude": 74.9167,
                "elevation": 291.0,
                "hourly": {
                    "time": ["2026-12-14T15:00", "2026-12-14T18:00", "2026-12-14T21:00", "2026-12-15T00:00"],
                    "temperature_2m": [13.1, 10.2, None, 4.9],
                },
            }
        )
        seen_urls: list[str] = []

        def fake_fetch(url: str, _timeout: int) -> tuple[int, str]:
            seen_urls.append(url)
            return 200, sample_single

        init_dt = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)
        pts = fetch_open_meteo_single_run(CHURU_STATION, "ecmwf_ifs025", init_dt, fetcher=fake_fetch)
        self.assertIn("timezone=UTC", seen_urls[0])
        self.assertIn("run=2026-12-14T00%3A00", seen_urls[0])
        # Null temperature at 21:00 UTC must be omitted, never turned into 0.0
        self.assertEqual(len(pts), 3)
        self.assertEqual(pts[0].init_time_utc, "2026-12-14T00:00:00Z")
        self.assertEqual(pts[0].assumed_available_utc, "2026-12-14T06:00:00Z")
        self.assertEqual(pts[0].lead_hours, 15.0)
        self.assertEqual(pts[-1].valid_time_utc, "2026-12-15T00:00:00Z")
        self.assertEqual(pts[-1].temperature_c, 4.9)

        # Previous runs benchmark & live forecast
        sample_prev = json.dumps(
            {
                "latitude": 28.25,
                "longitude": 74.9167,
                "elevation": 291.0,
                "hourly": {
                    "time": ["2026-01-11T15:00", "2026-01-12T00:00"],
                    "temperature_2m_previous_day1": [9.4, 2.8],
                },
            }
        )
        prev_pts = fetch_open_meteo_previous_runs_day1(
            CHURU_STATION,
            "gfs_global",
            date(2026, 1, 11),
            date(2026, 1, 12),
            fetcher=lambda _u, _t: (200, sample_prev),
        )
        self.assertEqual(len(prev_pts), 2)
        self.assertIsNone(prev_pts[0].init_time_utc)
        self.assertEqual(prev_pts[1].temperature_c, 2.8)

        live_pts = fetch_open_meteo_live_forecast(
            CHURU_STATION,
            "icon_global",
            fetcher=lambda _u, _t: (200, sample_single),
        )
        self.assertEqual(live_pts[0].regime, "live_forecast")
        self.assertEqual(len(live_pts), 3)

    def test_open_meteo_error_and_malformed_handling(self) -> None:
        with self.assertRaises(WeatherIngestionError):
            parse_open_meteo_hourly_payload(
                payload_json="{not-json",
                station=CHURU_STATION,
                model_id="ecmwf_ifs025",
                regime="single_run",
                value_key="temperature_2m",
                init_time_utc=None,
                fetched_at_utc="2026-12-19T00:00:00Z",
                source_url="https://example.test",
            )
        with self.assertRaises(WeatherIngestionError):
            parse_open_meteo_hourly_payload(
                payload_json=json.dumps({"error": True, "reason": "No run available"}),
                station=CHURU_STATION,
                model_id="ecmwf_ifs025",
                regime="single_run",
                value_key="temperature_2m",
                init_time_utc=None,
                fetched_at_utc="2026-12-19T00:00:00Z",
                source_url="https://example.test",
            )
        with self.assertRaises(WeatherIngestionError):
            fetch_open_meteo_single_run(
                CHURU_STATION,
                "unknown_model",
                datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc),
                fetcher=lambda _u, _t: (200, "{}"),
            )

    def test_ghcnh_psv_quality_flags_and_station_check(self) -> None:
        psv = "\n".join(
            [
                "STATION|DATE|LATITUDE|LONGITUDE|temperature|temperature_Quality_Code|temperature_Report_Type",
                "INM00042170|2026-01-12T00:00:00|28.25|74.9167|2.0|1|FM12",
                "INM00042170|2026-01-12T03:00:00|28.25|74.9167|5.5|2|FM12",
                "INM00042170|2026-01-12T06:00:00|28.25|74.9167||1|FM12",
            ]
        )
        obs = parse_ghcnh_psv(
            psv_text=psv,
            station=CHURU_STATION,
            fetched_at_utc="2026-12-19T00:00:00Z",
            source_url="https://example.test/ghcnh.psv",
        )
        self.assertEqual(len(obs), 3)
        self.assertEqual(obs[0].temperature_c, 2.0)
        self.assertEqual(obs[0].quality_code, "1")
        # Quality code 2 (suspect) must be rejected as None
        self.assertIsNone(obs[1].temperature_c)
        # Missing temperature stays None
        self.assertIsNone(obs[2].temperature_c)

        bad_station = psv.replace("INM00042170", "INM00042471")
        with self.assertRaises(WeatherIngestionError):
            parse_ghcnh_psv(
                psv_text=bad_station,
                station=CHURU_STATION,
                fetched_at_utc="2026-12-19T00:00:00Z",
                source_url="https://example.test/ghcnh.psv",
            )

    def test_ogimet_synop_parsing_and_sqlite_roundtrip(self) -> None:
        synop = "\n".join(
            [
                "# comment",
                "42170,2026,01,12,00,00,AAXX 12004 42170 31994 00000 10020 20010 333 59000=",
                "42170,2026,01,12,03,00,AAXX 12034 42170 31995 00000 10058 20020 333 10200 21005=",
                "42170,2026,01,12,06,00,AAXX 12064 42170 NIL=",
            ]
        )
        obs = parse_ogimet_synop(
            synop_text=synop,
            station=CHURU_STATION,
            fetched_at_utc="2026-12-19T00:00:00Z",
            source_url="https://example.test/synop",
        )
        self.assertEqual(len(obs), 2)
        self.assertEqual(obs[0].temperature_c, 2.0)
        self.assertEqual(obs[1].observed_at_utc, "2026-01-12T03:00:00Z")
        self.assertEqual(obs[1].reported_tmin_c, -0.5)
        self.assertIn("08:30 IST", obs[1].tmin_period_note or "")

        fc = parse_open_meteo_hourly_payload(
            payload_json=json.dumps(
                {
                    "latitude": 28.25,
                    "longitude": 74.9167,
                    "elevation": 291.0,
                    "hourly": {"time": ["2026-01-12T00:00"], "temperature_2m": [2.4]},
                }
            ),
            station=CHURU_STATION,
            model_id="ecmwf_ifs025",
            regime="single_run",
            value_key="temperature_2m",
            init_time_utc=datetime(2026, 1, 11, 0, 0, tzinfo=timezone.utc),
            fetched_at_utc="2026-12-19T00:00:00Z",
            source_url="https://example.test",
        )
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "weather.sqlite3"
            save_forecast_points(db, fc)
            save_observation_points(db, obs)
            fmap = load_forecast_map(db, CHURU_STATION.station_id, "single_run")
            omap = load_observation_map(db, CHURU_STATION.station_id, "ogimet_synop")
            self.assertEqual(fmap[("ecmwf_ifs025", "2026-01-12T00:00:00Z")].temperature_c, 2.4)
            self.assertEqual(omap["2026-01-12T03:00:00Z"].reported_tmin_c, -0.5)


if __name__ == "__main__":
    unittest.main()
