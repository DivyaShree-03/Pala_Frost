"""Read-only API Lambda handler behind API Gateway HTTP API (pala-v2-dev)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from pala_cloud.assessment import assess_churu_night
from pala_cloud.config import (
    CHURU_STATION,
    PILOT_LOCATIONS,
    PILOT_LOCATION_MAP,
    current_ist_night_date,
    evaluate_gps_location,
)
from pala_cloud.market import fetch_market_prices
from pala_cloud.open_meteo import fetch_churu_seven_models, fetch_point_weather


def _from_dynamodb(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _from_dynamodb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_dynamodb(v) for v in obj]
    return obj


def _json_response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(payload),
    }


def handle_api_request(
    event: dict,
    *,
    table: Any,
    point_weather_fetcher: Callable[..., dict] = fetch_point_weather,
    seven_model_fetcher: Callable[..., tuple[list[dict], list[dict[str, str]]]] = fetch_churu_seven_models,
    market_fetcher: Callable[..., dict] = fetch_market_prices,
) -> dict:
    rc = event.get("requestContext") or {}
    http_ctx = rc.get("http") or {}
    method = str(http_ctx.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http_ctx.get("path") or event.get("rawPath") or event.get("path") or "/")
    stage = str(rc.get("stage") or "")
    if stage and stage != "$default" and path.startswith(f"/{stage}/"):
        path = path[len(stage) + 1 :]
    query = event.get("queryStringParameters") or {}

    if method == "GET" and path == "/health":
        db_ok = False
        db_err = None
        try:
            _ = table.table_status
            db_ok = True
        except Exception as exc:
            db_err = str(exc)
        return _json_response(
            200 if db_ok else 503,
            {
                "status": "ok" if db_ok else "degraded",
                "service": "pala-v2-cloud-api",
                "cloud": "aws-sam",
                "stack": os.getenv("PALA_STACK_NAME", "pala-v2-dev"),
                "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "database": {"engine": "dynamodb", "ok": db_ok, "error": db_err},
                "market_api_key_configured": bool(os.getenv("DATA_GOV_IN_API_KEY", "").strip()),
                "live_actionable_alerts": False,
            },
        )

    if method == "GET" and path == "/api/locations":
        return _json_response(
            200,
            {
                "locations": [asdict(loc) for loc in PILOT_LOCATIONS],
                "gps_mapping_rule": {
                    "max_effective_radius_km": 10.0,
                    "max_accuracy_m": 1000.0,
                    "requires_confirmation": True,
                    "auto_assign": False,
                },
            },
        )

    if method == "POST" and path in ("/api/locations/check-gps", "/api/weather/gps-weather"):
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _json_response(400, {"detail": "Invalid JSON body"})
        gps_res = evaluate_gps_location(
            latitude=body.get("latitude"),
            longitude=body.get("longitude"),
            accuracy_m=body.get("accuracy_m"),
        )
        if path == "/api/locations/check-gps":
            return _json_response(200, gps_res)

        # Ephemeral local Open-Meteo weather; precise GPS coords are NEVER written to DynamoDB
        weather: dict | None = None
        weather_error: str | None = None
        area_label = "Your GPS location"
        lat = body.get("latitude")
        lon = body.get("longitude")
        if gps_res["status"] in ("SUGGEST_CHURU", "UNSUPPORTED_AREA") and lat is not None and lon is not None:
            area_label = (
                "Near Churu, Rajasthan"
                if gps_res["status"] == "SUGGEST_CHURU"
                else f"Area near {float(lat):.1f}°N, {float(lon):.1f}°E"
            )
            try:
                weather = point_weather_fetcher(
                    latitude=float(lat),
                    longitude=float(lon),
                    target_night_date=current_ist_night_date(),
                )
            except Exception as exc:
                weather_error = str(exc)
        return _json_response(
            200,
            {
                "gps": gps_res,
                "area_label": area_label,
                "assessment_available": False,
                "weather": weather,
                "weather_error": weather_error,
            },
        )

    if method == "GET" and path.startswith("/api/weather/pilot/") and path.endswith("/live"):
        loc_id = path.split("/")[4] if len(path.split("/")) >= 5 else ""
        loc = PILOT_LOCATION_MAP.get(loc_id)
        if loc is None:
            return _json_response(404, {"detail": "Unknown pilot location"})
        target_night = current_ist_night_date()
        try:
            weather = point_weather_fetcher(
                latitude=loc.latitude,
                longitude=loc.longitude,
                target_night_date=target_night,
            )
        except Exception as exc:
            return _json_response(503, {"detail": str(exc)})
        return _json_response(
            200,
            {
                "location_id": loc.location_id,
                "location_name": loc.name,
                "district": loc.district,
                "night_date": target_night.isoformat(),
                "assessment_available": loc.location_id == CHURU_STATION.location_id,
                **weather,
            },
        )

    if method == "GET" and path == "/api/assessment/churu/live":
        target_night = current_ist_night_date()
        force_refresh = str(query.get("refresh") or "").lower() == "true"
        if not force_refresh:
            resp = table.get_item(
                Key={
                    "pk": f"ASSESSMENT#{CHURU_STATION.location_id}",
                    "sk": f"NIGHT#{target_night.isoformat()}",
                }
            )
            item = resp.get("Item")
            if item:
                clean = _from_dynamodb(item)
                return _json_response(
                    200,
                    {
                        "assessment": clean["assessment"],
                        "current_temperature_c": clean.get("current_temperature_c"),
                        "current_observed_time_utc": clean.get("current_observed_time_utc"),
                        "fetch_errors": clean.get("fetch_errors", []),
                        "used_cache": True,
                    },
                )

        # Read-only API Lambda computes live screening in-memory without mutating DynamoDB
        points, errors = seven_model_fetcher(
            latitude=CHURU_STATION.latitude,
            longitude=CHURU_STATION.longitude,
        )
        cur_weather: dict | None = None
        try:
            cur_weather = point_weather_fetcher(
                latitude=CHURU_STATION.latitude,
                longitude=CHURU_STATION.longitude,
                target_night_date=target_night,
            )
        except Exception:
            cur_weather = None
        assessment = assess_churu_night(
            target_night_date=target_night,
            forecast_points=points,
            is_validated_for_live_alerts=False,
        )
        return _json_response(
            200,
            {
                "assessment": assessment,
                "current_temperature_c": cur_weather["current_temperature_c"] if cur_weather else None,
                "current_observed_time_utc": (
                    cur_weather["current_observed_time_utc"] if cur_weather else None
                ),
                "fetch_errors": errors,
                "used_cache": False,
            },
        )

    if method == "GET" and path in ("/api/market/prices", "/api/market/mustard"):
        district = query.get("district")
        return _json_response(200, market_fetcher(district=district))

    if method == "GET" and path == "/api/alerts":
        mode = str(query.get("mode") or "ALL").upper()
        modes = ("LIVE", "REPLAY") if mode == "ALL" else (mode,)
        alerts: list[dict] = []
        for m in modes:
            pk_val = f"ALERT#{m}#{CHURU_STATION.location_id}"
            try:
                from boto3.dynamodb.conditions import Key

                cond: Any = Key("pk").eq(pk_val)
            except ImportError:
                cond = pk_val
            res = table.query(
                KeyConditionExpression=cond,
                ScanIndexForward=False,
                Limit=15,
            )
            alerts.extend(_from_dynamodb(item) for item in res.get("Items", []))
        return _json_response(200, {"mode_filter": mode, "count": len(alerts), "alerts": alerts})

    return _json_response(404, {"detail": "Not found"})


def lambda_handler(event: dict, context: Any) -> dict:
    import boto3

    table_name = os.environ["PALA_DYNAMODB_TABLE"]
    table = boto3.resource("dynamodb").Table(table_name)
    return handle_api_request(event, table=table)
