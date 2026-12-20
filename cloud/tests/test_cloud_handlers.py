"""Cloud hardening & parity integration tests for Phase 4A SAM infrastructure."""
from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT / "backend"
CLOUD_ROOT = ROOT / "cloud"
CLOUD_SRC = CLOUD_ROOT / "src"

for p in (str(CLOUD_SRC), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.weather.ingestion import ForecastPoint  # noqa: E402
from app.weather.stations import CHURU_STATION as LOCAL_CHURU  # noqa: E402
from app.weather.assessment import assess_night_forecast  # noqa: E402

from pala_cloud.api_handler import handle_api_request  # noqa: E402
from pala_cloud.assessment import assess_churu_night  # noqa: E402
from pala_cloud.config import FORECAST_MODELS, current_ist_night_date, night_utc_bounds  # noqa: E402
from pala_cloud.market import fetch_market_prices, fetch_rajasthan_market_bundle  # noqa: E402
from pala_cloud.weather_handler import run_churu_weather_job  # noqa: E402


class FakeConditionError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code, "Message": "Duplicate"}}


class FakeDynamoTable:
    """In-memory DynamoDB Table double supporting GetItem, PutItem (ConditionExpression), and Query."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}
        self.table_status = "ACTIVE"
        self.put_calls = 0

    def put_item(
        self,
        Item: dict,  # noqa: N803
        ConditionExpression: str | None = None,  # noqa: N803
        ExpressionAttributeValues: dict | None = None,  # noqa: N803
    ) -> dict:
        self.put_calls += 1
        key = (Item["pk"], Item["sk"])
        if ConditionExpression and key in self.items:
            existing = self.items[key]
            if "assessment_state IN (:warm, :stale)" in ConditionExpression and ExpressionAttributeValues:
                allowed = {
                    ExpressionAttributeValues.get(":warm"),
                    ExpressionAttributeValues.get(":stale"),
                }
                if existing.get("assessment_state") not in allowed:
                    raise FakeConditionError("ConditionalCheckFailedException")
            elif "attribute_not_exists(pk)" in ConditionExpression:
                raise FakeConditionError("ConditionalCheckFailedException")
        self.items[key] = dict(Item)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_item(self, Key: dict) -> dict:  # noqa: N803
        item = self.items.get((Key["pk"], Key["sk"]))
        return {"Item": dict(item)} if item is not None else {}

    def query(self, **kwargs) -> dict:
        cond = kwargs.get("KeyConditionExpression")
        pk_match = cond if isinstance(cond, str) else None
        results = [
            dict(v)
            for (pk, _sk), v in sorted(self.items.items(), reverse=True)
            if pk.startswith("ALERT#") and (pk_match is None or pk == pk_match)
        ]
        return {"Items": results}


def _night_hours(now_utc: datetime) -> list[str]:
    night_date = current_ist_night_date(now_utc)
    start_utc, end_utc = night_utc_bounds(night_date)
    cur = start_utc.replace(minute=0, second=0, microsecond=0)
    if cur < start_utc:
        cur += timedelta(hours=1)
    hours: list[str] = []
    while cur <= end_utc:
        if start_utc <= cur <= end_utc and not (cur.hour == 3 and cur.minute == 0):
            hours.append(cur.isoformat().replace("+00:00", "Z"))
        cur += timedelta(hours=1)
    return hours


def _build_paired_points(
    now_utc: datetime,
    model_hourly_fn,
    *,
    fetched_at: datetime | None = None,
    skip_last_hour_for: str | None = None,
) -> tuple[list[dict], list[ForecastPoint]]:
    hours = _night_hours(now_utc)
    fetched = (fetched_at or now_utc).isoformat().replace("+00:00", "Z")
    cloud_pts: list[dict] = []
    local_pts: list[ForecastPoint] = []
    for m_id in FORECAST_MODELS:
        for idx, ts in enumerate(hours):
            if skip_last_hour_for == m_id and idx == len(hours) - 1:
                continue
            temp_val = float(model_hourly_fn(m_id, idx))
            cloud_pts.append(
                {
                    "station_id": "churu_wmo_42170",
                    "model_id": m_id,
                    "valid_time_utc": ts,
                    "temperature_c": temp_val,
                    "fetched_at_utc": fetched,
                }
            )
            local_pts.append(
                ForecastPoint(
                    station_id="churu_wmo_42170",
                    model_id=m_id,
                    regime="live_forecast",
                    valid_time_utc=ts,
                    temperature_c=temp_val,
                    init_time_utc=None,
                    assumed_available_utc=None,
                    lead_hours=None,
                    fetched_at_utc=fetched,
                    source_url="https://api.open-meteo.com/v1/forecast",
                    grid_lat=LOCAL_CHURU.latitude,
                    grid_lon=LOCAL_CHURU.longitude,
                    grid_elevation_m=LOCAL_CHURU.elevation_m,
                )
            )
    return cloud_pts, local_pts


class CloudPhase4AHardeningTests(unittest.TestCase):
    def test_sam_template_security_and_isolation_invariants(self) -> None:
        raw = (CLOUD_ROOT / "template.yaml").read_text(encoding="utf-8")
        self.assertNotIn("pala-dev", raw)
        self.assertIn("pala-v2-dev", raw)
        self.assertIn("Default: DISABLED", raw)
        self.assertIn("RetentionInDays: 7", raw)
        self.assertIn("NoEcho: true", raw)
        self.assertIn("PALA_LIVE_ALERTS_ENABLED: 'false'", raw)
        self.assertIn("Path: /api/insights/churu", raw)
        self.assertIn("cron(30 0,8,16 * * ? *)", raw)
        self.assertIn("ScheduleExpressionTimezone: Asia/Kolkata", raw)
        self.assertIn("ThrottlingBurstLimit: 20", raw)
        self.assertIn("ThrottlingRateLimit: 10", raw)
        self.assertIn("Timeout: 120", raw)
        self.assertIn("ssm:GetParameter", raw)

        # ReadOnlyApiRole has zero write permissions or SSM access; ApiFunction has zero secret env vars
        api_role_block = raw.split("ReadOnlyApiRole:")[1].split("WeatherAssessmentFunction:")[0]
        self.assertIn("dynamodb:GetItem", api_role_block)
        self.assertIn("dynamodb:Query", api_role_block)
        self.assertNotIn("dynamodb:PutItem", api_role_block)
        self.assertNotIn("dynamodb:DeleteItem", api_role_block)
        self.assertNotIn("dynamodb:UpdateItem", api_role_block)
        self.assertNotIn("ssm:GetParameter", api_role_block)

        api_fn_block = raw.split("ApiFunction:")[1].split("SchedulerInvokeRole:")[0]
        self.assertNotIn("DATA_GOV_IN_API_KEY", api_fn_block)
        self.assertNotIn("DATA_GOV_IN_SSM_PARAM", api_fn_block)

        weather_fn_block = raw.split("WeatherAssessmentFunction:")[1].split("PalaHttpApi:")[0]
        self.assertIn("DATA_GOV_IN_SSM_PARAM", weather_fn_block)

    def test_local_and_cloud_assessment_exact_parity_across_all_states(self) -> None:
        now_utc = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
        target_night = current_ist_night_date(now_utc)

        scenarios = [
            # 1. Strong cold agreement (all <= 5.0 C)
            ("strong_cold", lambda m, _i: 3.0 if m == "ecmwf_ifs025" else 4.5, now_utc, None),
            # 2. Cold disagreement via ECMWF <= 5.0 C
            ("ecmwf_cold_disagree", lambda m, _i: 4.1 if m == "ecmwf_ifs025" else 6.8, now_utc, None),
            # 3. Cold disagreement where ECMWF > 5.0 C while hourly 7-model median <= 5.0 C
            (
                "median_cold_disagree",
                lambda m, _i: 5.4 if m in ("ecmwf_ifs025", "gfs_global", "ukmo_global_deterministic_10km") else 4.4,
                now_utc,
                None,
            ),
            # 4. Split models (minority <= 5.0 C while ECMWF & median > 5.0 C)
            ("split", lambda m, _i: 4.6 if m in ("jma_seamless", "gem_global") else 7.2, now_utc, None),
            # 5. All warm > 5.0 C
            ("above_5c", lambda _m, _i: 8.5, now_utc, None),
            # 6. Stale > 12h
            ("stale_13h", lambda _m, _i: 3.0, now_utc - timedelta(hours=13), None),
            # 7. Missing 1 hour for one model
            ("incomplete_hour", lambda _m, _i: 3.0, now_utc, "jma_seamless"),
        ]

        for label, fn, fetched_dt, skip_model in scenarios:
            with self.subTest(scenario=label):
                cloud_pts, local_pts = _build_paired_points(
                    now_utc, fn, fetched_at=fetched_dt, skip_last_hour_for=skip_model
                )
                local_res = assess_night_forecast(
                    station=LOCAL_CHURU,
                    validation_status="preliminary_temp_only",
                    target_night_date=target_night,
                    forecast_points=local_pts,
                    data_mode="LIVE",
                    reference_now_utc=now_utc,
                    is_validated_for_live_alerts=False,
                )
                cloud_res = assess_churu_night(
                    target_night_date=target_night,
                    forecast_points=cloud_pts,
                    reference_now_utc=now_utc,
                    is_validated_for_live_alerts=False,
                )
                for field in (
                    "state",
                    "cold_signal",
                    "agreement",
                    "uncertainty_level",
                    "models_cross_threshold",
                    "ecmwf_full_window_min_c",
                    "ensemble_median_full_window_min_c",
                    "ecmwf_sampled_4hr_min_c",
                    "ensemble_median_sampled_4hr_min_c",
                    "model_spread_range_c",
                    "actionable_live_eligible",
                ):
                    self.assertEqual(
                        cloud_res[field],
                        getattr(local_res, field),
                        f"Mismatch on {label}.{field}",
                    )

    def test_public_read_endpoints_zero_upstream_calls_stale_and_research_compatibility(self) -> None:
        table = FakeDynamoTable()
        now_utc = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)

        # Before WeatherAssessmentFunction runs: empty DynamoDB must NEVER trigger HTTP or invent safe weather
        def fail_upstream(*_args, **_kwargs):
            raise AssertionError("Public GET endpoint attempted outbound HTTP call!")

        with patch.object(urllib.request, "urlopen", side_effect=fail_upstream):
            empty_churu = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/assessment/churu/live"}}},
                table=table,
                now_utc=now_utc,
            )
            e_body = json.loads(empty_churu["body"])
            self.assertEqual(e_body["assessment"]["state"], "INCOMPLETE_OR_STALE_FORECAST")
            self.assertFalse(e_body["assessment"]["actionable_live_eligible"])

            empty_market = handle_api_request(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/api/market/prices"}},
                    "queryStringParameters": {"district": "Churu"},
                },
                table=table,
                now_utc=now_utc,
            )
            m_body = json.loads(empty_market["body"])
            self.assertFalse(m_body["prices_retrieved"])
            self.assertEqual(m_body["reason_code"], "no_persisted_market_data")

        # Run bounded backend worker to populate DynamoDB (using fake fetchers)
        cloud_pts, _ = _build_paired_points(
            now_utc,
            lambda m, _i: 4.1 if m == "ecmwf_ifs025" else 6.5,
            fetched_at=now_utc,
        )
        fake_market = fetch_market_prices(
            district="Churu",
            getter=lambda u, _t: (
                (200, json.dumps({"records": []}))
                if "filters%5Bdistrict%5D=" in u
                else (
                    200,
                    json.dumps(
                        {
                            "records": [
                                {
                                    "commodity": "Mustard",
                                    "market": "Malpura APMC",
                                    "district": "Tonk",
                                    "state": "Rajasthan",
                                    "variety": "Yellow",
                                    "grade": "FAQ",
                                    "arrival_date": "20/12/2026",
                                    "modal_price": "8445",
                                }
                            ]
                        }
                    ),
                )
            ),
            api_key_override="CLOUD_SECRET_TEST",
        )
        # First warm run -> NO_COLD_SIGNAL_ABOVE_5C must NOT create an alert row,
        # and subsequent cold run on same night MUST succeed and deduplicate thereafter!
        warm_pts, _ = _build_paired_points(now_utc, lambda _m, _i: 8.2, fetched_at=now_utc)
        warm_job = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (warm_pts, []),
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 22.0,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 8.2,
                "fetched_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
                "source": "Open-Meteo ECMWF IFS",
            },
            market_fetcher=lambda district=None: {
                **fake_market,
                "checked_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
            },
            now_utc=now_utc,
        )
        self.assertEqual(warm_job["state"], "NO_COLD_SIGNAL_ABOVE_5C")
        self.assertFalse(warm_job["alert_created"])
        self.assertFalse(warm_job["market_skipped_cached"])

        # Subsequent cold run same night succeeds and skips redundant AGMARKNET while cache < 12h
        job1 = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (cloud_pts, []),
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 19.0,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 4.1,
                "fetched_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
                "source": "Open-Meteo ECMWF IFS",
            },
            market_fetcher=lambda **_kw: (_ for _ in ()).throw(AssertionError("Redundant AGMARKNET call!")),
            market_bundle_fetcher=lambda **_kw: (_ for _ in ()).throw(AssertionError("Redundant AGMARKNET call!")),
            now_utc=now_utc + timedelta(hours=2),
        )
        self.assertTrue(job1["alert_created"])
        self.assertTrue(job1["market_skipped_cached"])
        self.assertEqual(job1["pilot_saved_count"], 6)
        self.assertEqual(job1["market_saved_count"], 0)

        # Second cold run same night must deduplicate LIVE alert and still skip redundant AGMARKNET
        job2 = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (cloud_pts, []),
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 19.0,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 4.1,
                "fetched_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
                "source": "Open-Meteo ECMWF IFS",
            },
            market_fetcher=lambda **_kw: (_ for _ in ()).throw(AssertionError("Redundant AGMARKNET call!")),
            market_bundle_fetcher=lambda **_kw: (_ for _ in ()).throw(AssertionError("Redundant AGMARKNET call!")),
            now_utc=now_utc + timedelta(hours=4),
        )
        self.assertFalse(job2["alert_created"])
        self.assertTrue(job2["market_skipped_cached"])
        puts_before_gets = table.put_calls

        # Public GET endpoints MUST serve persisted data with ZERO upstream HTTP calls
        with patch.object(urllib.request, "urlopen", side_effect=fail_upstream):
            health = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/health"}}},
                table=table,
                now_utc=now_utc,
            )
            self.assertEqual(health["statusCode"], 200)
            self.assertTrue(json.loads(health["body"])["persisted_read_only"])

            churu_live = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/assessment/churu/live"}}},
                table=table,
                now_utc=now_utc,
            )
            c_body = json.loads(churu_live["body"])
            self.assertTrue(c_body["used_cache"])
            self.assertEqual(c_body["assessment"]["state"], "COLD_SIGNAL_WITH_DISAGREEMENT")
            self.assertEqual(c_body["current_temperature_c"], 19.0)

            pilot = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/weather/pilot/harsawa_bara_sikar_demo/live"}}},
                table=table,
                now_utc=now_utc,
            )
            p_body = json.loads(pilot["body"])
            self.assertFalse(p_body["assessment_available"])
            self.assertFalse(p_body["stale"])
            self.assertEqual(p_body["current_temperature_c"], 19.0)

            insights = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/insights/churu"}}},
                table=table,
                now_utc=now_utc,
            )
            i_body = json.loads(insights["body"])
            self.assertTrue(i_body["available"])
            self.assertEqual(i_body["t06_status"], "BLOCKED")
            self.assertEqual(i_body["report"]["january_previous_runs_benchmark"]["valid_nights"], 19)
            self.assertEqual(i_body["report"]["december_single_runs"]["valid_nights"], 10)

            mkt = handle_api_request(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/api/market/prices"}},
                    "queryStringParameters": {"district": "Churu"},
                },
                table=table,
                now_utc=now_utc,
            )
            mk_body = json.loads(mkt["body"])
            self.assertTrue(mk_body["prices_retrieved"])
            self.assertEqual(mk_body["records"][0]["modal_price"], 8445.0)
            self.assertNotIn("CLOUD_SECRET_TEST", json.dumps(mk_body))

            alerts = handle_api_request(
                {
                    "requestContext": {"http": {"method": "GET", "path": "/api/alerts"}},
                    "queryStringParameters": {"mode": "ALL"},
                },
                table=table,
                now_utc=now_utc,
            )
            al_body = json.loads(alerts["body"])
            self.assertEqual(al_body["count"], 1)
            self.assertFalse(al_body["alerts"][0]["actionable"])

            # 12.5 hours later -> persisted forecast MUST fail-closed as INCOMPLETE_OR_STALE_FORECAST
            later = now_utc + timedelta(hours=12, minutes=30)
            stale_churu = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/assessment/churu/live"}}},
                table=table,
                now_utc=later,
            )
            sc_body = json.loads(stale_churu["body"])
            self.assertEqual(sc_body["assessment"]["state"], "INCOMPLETE_OR_STALE_FORECAST")
            self.assertIsNone(sc_body["current_temperature_c"])

            stale_pilot = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/api/weather/pilot/harsawa_bara_sikar_demo/live"}}},
                table=table,
                now_utc=later,
            )
            self.assertTrue(json.loads(stale_pilot["body"])["stale"])
            self.assertIsNone(json.loads(stale_pilot["body"])["current_temperature_c"])

        self.assertEqual(table.put_calls, puts_before_gets)

    def test_ssm_resolution_slow_upstream_and_incomplete_ingestion_fail_safely(self) -> None:
        table = FakeDynamoTable()
        now_utc = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)

        class FakeSsm:
            def get_parameter(self, Name: str, WithDecryption: bool = True) -> dict:  # noqa: N803
                self.called = (Name, WithDecryption)
                return {"Parameter": {"Value": "SSM_TOP_SECRET_VALUE"}}

        # Slow upstream market bundle times out safely without leaking key
        with patch.dict(
            os.environ,
            {"DATA_GOV_IN_API_KEY": "", "DATA_GOV_IN_SSM_PARAM": "/pala-v2-dev/data-gov-in-api-key"},
            clear=False,
        ):
            bundle = fetch_rajasthan_market_bundle(
                districts=["Churu", "Bharatpur"],
                getter=lambda _u, _t: (_ for _ in ()).throw(TimeoutError("upstream slow")),
                ssm_client=FakeSsm(),
                budget_seconds=5.0,
            )
        self.assertEqual(bundle["ALL"]["status"], "upstream_timeout")
        self.assertFalse(bundle["ALL"]["prices_retrieved"])
        self.assertNotIn("SSM_TOP_SECRET_VALUE", json.dumps(bundle))

        # Incomplete 6/7 models + slow/failing pilot weather still persists INCOMPLETE_OR_STALE_FORECAST safely
        partial_pts, _ = _build_paired_points(
            now_utc,
            lambda _m, _i: 2.0,
            fetched_at=now_utc,
            skip_last_hour_for="ukmo_global_deterministic_10km",
        )
        res = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (partial_pts, [{"model_id": "ukmo_global_deterministic_10km", "error": "timeout"}]),
            point_weather_fetcher=lambda **_kw: (_ for _ in ()).throw(TimeoutError("slow open-meteo")),
            market_bundle_fetcher=lambda **_kw: bundle,
            now_utc=now_utc,
            job_budget_seconds=20.0,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["state"], "INCOMPLETE_OR_STALE_FORECAST")
        self.assertFalse(res["alert_created"])
        self.assertEqual(res["pilot_saved_count"], 0)
        self.assertGreaterEqual(res["market_saved_count"], 1)


if __name__ == "__main__":
    unittest.main()
