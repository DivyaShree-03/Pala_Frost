"""Cloud integration tests for Phase 4A SAM template and Lambda handlers (no AWS mutations)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

CLOUD_ROOT = Path(__file__).resolve().parent.parent
CLOUD_SRC = CLOUD_ROOT / "src"
if str(CLOUD_SRC) not in sys.path:
    sys.path.insert(0, str(CLOUD_SRC))

from pala_cloud.api_handler import handle_api_request  # noqa: E402
from pala_cloud.config import FORECAST_MODELS, current_ist_night_date, night_utc_bounds  # noqa: E402
from pala_cloud.market import fetch_market_prices  # noqa: E402
from pala_cloud.weather_handler import run_churu_weather_job  # noqa: E402


class FakeConditionError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code, "Message": "Duplicate"}}


class FakeDynamoTable:
    """In-memory DynamoDB Table double enforcing PutItem ConditionExpression and Key queries."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}
        self.table_status = "ACTIVE"
        self.put_calls = 0

    def put_item(self, Item: dict, ConditionExpression: str | None = None) -> dict:  # noqa: N803
        self.put_calls += 1
        key = (Item["pk"], Item["sk"])
        if ConditionExpression and "attribute_not_exists(pk)" in ConditionExpression:
            if key in self.items:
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


def _make_full_night_points(now_utc: datetime, model_temps: dict[str, float]) -> list[dict]:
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
    fetched = now_utc.isoformat().replace("+00:00", "Z")
    pts: list[dict] = []
    for m_id, temp_val in model_temps.items():
        for ts in hours:
            pts.append(
                {
                    "model_id": m_id,
                    "valid_time_utc": ts,
                    "temperature_c": temp_val,
                    "fetched_at_utc": fetched,
                }
            )
    return pts


class CloudPhase4ATests(unittest.TestCase):
    def test_sam_template_safety_invariants(self) -> None:
        raw = (CLOUD_ROOT / "template.yaml").read_text(encoding="utf-8")
        # Must isolate from original pala-dev stack
        self.assertNotIn("pala-dev", raw)
        self.assertIn("pala-v2-dev", raw)
        self.assertIn("Default: DISABLED", raw)
        self.assertIn("RetentionInDays: 7", raw)
        self.assertIn("NoEcho: true", raw)
        self.assertIn("PALA_LIVE_ALERTS_ENABLED: 'false'", raw)

        # ReadOnlyApiRole must not have DynamoDB write permissions
        api_role_block = raw.split("ReadOnlyApiRole:")[1].split("WeatherAssessmentFunction:")[0]
        self.assertIn("dynamodb:GetItem", api_role_block)
        self.assertIn("dynamodb:Query", api_role_block)
        self.assertNotIn("dynamodb:PutItem", api_role_block)
        self.assertNotIn("dynamodb:DeleteItem", api_role_block)
        self.assertNotIn("dynamodb:UpdateItem", api_role_block)

    def test_weather_lambda_dynamo_persistence_idempotency_and_api_readonly_integration(self) -> None:
        table = FakeDynamoTable()
        now_utc = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
        disagreement_temps = {m: 6.2 for m in FORECAST_MODELS}
        disagreement_temps["ecmwf_ifs025"] = 4.2
        points = _make_full_night_points(now_utc, disagreement_temps)

        res1 = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (points, []),
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 18.4,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 4.2,
                "fetched_at_utc": "2026-12-20T10:00:00Z",
                "source": "Open-Meteo ECMWF IFS",
            },
            now_utc=now_utc,
        )
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["state"], "COLD_SIGNAL_WITH_DISAGREEMENT")
        self.assertTrue(res1["alert_created"])

        # Re-running on same night must NOT create a duplicate alert
        res2 = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: (points, []),
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 18.4,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 4.2,
                "fetched_at_utc": "2026-12-20T10:00:00Z",
                "source": "Open-Meteo ECMWF IFS",
            },
            now_utc=now_utc,
        )
        self.assertFalse(res2["alert_created"])
        puts_before_api = table.put_calls

        # API Lambda serves cached Churu assessment & alerts without calling PutItem
        with patch.dict(os.environ, {"DATA_GOV_IN_API_KEY": ""}, clear=False):
            health = handle_api_request(
                {"requestContext": {"http": {"method": "GET", "path": "/health"}}},
                table=table,
            )
            self.assertEqual(health["statusCode"], 200)
            h_body = json.loads(health["body"])
            self.assertEqual(h_body["cloud"], "aws-sam")
            self.assertFalse(h_body["live_actionable_alerts"])
            self.assertFalse(h_body["market_api_key_configured"])

        locs = handle_api_request(
            {"requestContext": {"http": {"method": "GET", "path": "/api/locations"}}},
            table=table,
        )
        self.assertEqual(
            [x["name"] for x in json.loads(locs["body"])["locations"]],
            ["Churu", "Bharatpur", "Fatehpur", "Harsawa Bara", "Jhunjhunu", "Nagaur"],
        )

        churu_live = handle_api_request(
            {"requestContext": {"http": {"method": "GET", "path": "/api/assessment/churu/live"}}},
            table=table,
        )
        c_body = json.loads(churu_live["body"])
        self.assertTrue(c_body["used_cache"])
        self.assertEqual(c_body["assessment"]["state"], "COLD_SIGNAL_WITH_DISAGREEMENT")
        self.assertEqual(c_body["current_temperature_c"], 18.4)

        alerts_resp = handle_api_request(
            {
                "requestContext": {"http": {"method": "GET", "path": "/api/alerts"}},
                "queryStringParameters": {"mode": "ALL"},
            },
            table=table,
        )
        a_body = json.loads(alerts_resp["body"])
        self.assertEqual(a_body["count"], 1)
        self.assertFalse(a_body["alerts"][0]["actionable"])

        # Ephemeral GPS weather never writes to DynamoDB
        gps_resp = handle_api_request(
            {
                "requestContext": {"http": {"method": "POST", "path": "/api/weather/gps-weather"}},
                "body": json.dumps({"latitude": 28.6139, "longitude": 77.2090, "accuracy_m": 25.0}),
            },
            table=table,
            point_weather_fetcher=lambda **_kw: {
                "current_temperature_c": 20.1,
                "current_observed_time_utc": "2026-12-20T10:00:00Z",
                "tonight_min_c": 10.5,
                "fetched_at_utc": "2026-12-20T10:00:00Z",
                "source": "Open-Meteo ECMWF IFS",
            },
        )
        g_body = json.loads(gps_resp["body"])
        self.assertEqual(g_body["gps"]["status"], "UNSUPPORTED_AREA")
        self.assertFalse(g_body["assessment_available"])
        self.assertEqual(table.put_calls, puts_before_api)

    def test_cloud_incomplete_guard_and_market_diagnostics(self) -> None:
        table = FakeDynamoTable()
        now_utc = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
        res = run_churu_weather_job(
            table=table,
            seven_model_fetcher=lambda **_kw: ([], [{"model_id": "ecmwf_ifs025", "error": "down"}]),
            point_weather_fetcher=lambda **_kw: (_ for _ in ()).throw(RuntimeError("offline")),
            now_utc=now_utc,
        )
        self.assertEqual(res["state"], "INCOMPLETE_OR_STALE_FORECAST")

        # Cloud market diagnostics never leak secret key
        secret = "CLOUD_SECRET_KEY_XYZ"

        def market_getter(url: str, _t: int) -> tuple[int, str]:
            if "filters%5Bdistrict%5D=Churu" in url:
                return 200, json.dumps({"records": []})
            return 200, json.dumps(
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
            )

        ok_m = fetch_market_prices(
            district="Churu",
            getter=market_getter,
            api_key_override=secret,
        )
        self.assertEqual(ok_m["status"], "live_records_available")
        self.assertEqual(ok_m["scope"], "rajasthan_wide")
        self.assertEqual(ok_m["records"][0]["modal_price"], 8445.0)
        self.assertNotIn(secret, json.dumps(ok_m))


if __name__ == "__main__":
    unittest.main()
