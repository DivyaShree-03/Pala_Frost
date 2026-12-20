"""Read-only API Lambda handler behind API Gateway HTTP API (pala-v2-dev).

Public weather and market GET endpoints read strictly from persisted DynamoDB
items or bundled sanitized research data and never trigger upstream HTTP calls.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from pala_cloud.assessment import parse_utc, revalidate_persisted_assessment
from pala_cloud.config import (
    CHURU_STATION,
    MAX_LIVE_FORECAST_AGE_HOURS,
    PILOT_LOCATIONS,
    PILOT_LOCATION_MAP,
    current_ist_night_date,
    evaluate_gps_location,
)
from pala_cloud.market import AGMARKNET_PORTAL_URL
from pala_cloud.open_meteo import fetch_point_weather

INSIGHTS_REPORT_PATH = Path(__file__).resolve().parent / "data" / "t06_validation_report.json"
MAX_MARKET_CACHE_HOURS = 24.0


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


def _is_fresh_iso(raw_iso: Any, now_utc: datetime, max_hours: float) -> bool:
    if not raw_iso:
        return False
    try:
        dt = parse_utc(str(raw_iso))
    except (TypeError, ValueError):
        return False
    age_h = (now_utc - dt).total_seconds() / 3600.0
    return -0.1 <= age_h <= max_hours


def _load_insights_payload() -> dict:
    if not INSIGHTS_REPORT_PATH.is_file():
        return {
            "available": False,
            "t06_status": "BLOCKED",
            "qualification": "Phase 1B validation report not bundled in cloud deployment.",
            "report": None,
        }
    data = json.loads(INSIGHTS_REPORT_PATH.read_text(encoding="utf-8"))
    return {
        "available": True,
        "t06_status": "BLOCKED",
        "qualification": (
            "Preliminary temperature-validation evidence only. T06 remains BLOCKED because December "
            "Single Runs use assumed publication delays (4.5–6.0 h) rather than independently verified "
            "publication timestamps. Station air temperature does not prove field-level frost accuracy."
        ),
        "report": data,
    }


def handle_api_request(
    event: dict,
    *,
    table: Any,
    point_weather_fetcher: Callable[..., dict] = fetch_point_weather,
    now_utc: datetime | None = None,
) -> dict:
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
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
                "timestamp_utc": ref_now.isoformat().replace("+00:00", "Z"),
                "database": {"engine": "dynamodb", "ok": db_ok, "error": db_err},
                "persisted_read_only": True,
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

        weather: dict | None = None
        weather_error: str | None = None
        area_label = "Your GPS location"
        lat = body.get("latitude")
        lon = body.get("longitude")
        target_night = current_ist_night_date(ref_now)

        if gps_res["status"] == "SUGGEST_CHURU":
            area_label = "Near Churu, Rajasthan"
            # Read persisted Churu snapshot cleanly without hitting upstream Open-Meteo
            resp = table.get_item(
                Key={
                    "pk": f"PILOT_WEATHER#{CHURU_STATION.location_id}",
                    "sk": f"NIGHT#{target_night.isoformat()}",
                }
            )
            item = resp.get("Item")
            if item:
                clean = _from_dynamodb(item)
                if _is_fresh_iso(clean.get("fetched_at_utc"), ref_now, MAX_LIVE_FORECAST_AGE_HOURS):
                    weather = {
                        "current_temperature_c": clean.get("current_temperature_c"),
                        "current_observed_time_utc": clean.get("current_observed_time_utc"),
                        "tonight_min_c": clean.get("tonight_min_c"),
                        "fetched_at_utc": clean.get("fetched_at_utc"),
                        "source": clean.get("source", "Open-Meteo ECMWF IFS"),
                    }
        elif gps_res["status"] == "UNSUPPORTED_AREA" and lat is not None and lon is not None:
            area_label = f"Area near {float(lat):.1f}°N, {float(lon):.1f}°E"
            # Bounded ephemeral coordinate weather without persisting GPS coordinates
            try:
                weather = point_weather_fetcher(
                    latitude=float(lat),
                    longitude=float(lon),
                    target_night_date=target_night,
                    timeout_s=5,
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
        target_night = current_ist_night_date(ref_now)
        resp = table.get_item(
            Key={
                "pk": f"PILOT_WEATHER#{loc.location_id}",
                "sk": f"NIGHT#{target_night.isoformat()}",
            }
        )
        item = resp.get("Item")
        if not item:
            return _json_response(
                200,
                {
                    "location_id": loc.location_id,
                    "location_name": loc.name,
                    "district": loc.district,
                    "night_date": target_night.isoformat(),
                    "assessment_available": loc.location_id == CHURU_STATION.location_id,
                    "current_temperature_c": None,
                    "current_observed_time_utc": None,
                    "tonight_min_c": None,
                    "fetched_at_utc": None,
                    "stale": True,
                },
            )
        clean = _from_dynamodb(item)
        fresh = _is_fresh_iso(clean.get("fetched_at_utc"), ref_now, MAX_LIVE_FORECAST_AGE_HOURS)
        return _json_response(
            200,
            {
                "location_id": loc.location_id,
                "location_name": loc.name,
                "district": loc.district,
                "night_date": target_night.isoformat(),
                "assessment_available": loc.location_id == CHURU_STATION.location_id,
                "current_temperature_c": clean.get("current_temperature_c") if fresh else None,
                "current_observed_time_utc": clean.get("current_observed_time_utc") if fresh else None,
                "tonight_min_c": clean.get("tonight_min_c") if fresh else None,
                "fetched_at_utc": clean.get("fetched_at_utc"),
                "stale": not fresh,
            },
        )

    if method == "GET" and path == "/api/assessment/churu/live":
        # Strictly reads persisted DynamoDB snapshot and re-enforces 12-hour freshness guard
        target_night = current_ist_night_date(ref_now)
        resp = table.get_item(
            Key={
                "pk": f"ASSESSMENT#{CHURU_STATION.location_id}",
                "sk": f"NIGHT#{target_night.isoformat()}",
            }
        )
        item = resp.get("Item")
        if not item:
            assessment = revalidate_persisted_assessment(
                None,
                target_night_date=target_night,
                reference_now_utc=ref_now,
            )
            return _json_response(
                200,
                {
                    "assessment": assessment,
                    "current_temperature_c": None,
                    "current_observed_time_utc": None,
                    "fetch_errors": [],
                    "used_cache": False,
                },
            )

        clean = _from_dynamodb(item)
        assessment = revalidate_persisted_assessment(
            clean.get("assessment"),
            target_night_date=target_night,
            reference_now_utc=ref_now,
        )
        is_stale = assessment["state"] == "INCOMPLETE_OR_STALE_FORECAST"
        return _json_response(
            200,
            {
                "assessment": assessment,
                "current_temperature_c": None if is_stale else clean.get("current_temperature_c"),
                "current_observed_time_utc": (
                    None if is_stale else clean.get("current_observed_time_utc")
                ),
                "fetch_errors": clean.get("fetch_errors", []),
                "used_cache": True,
            },
        )

    if method == "GET" and path == "/api/insights/churu":
        return _json_response(200, _load_insights_payload())

    if method == "GET" and path in ("/api/market/prices", "/api/market/mustard"):
        # Strictly reads persisted DynamoDB market snapshots; zero upstream AGMARKNET HTTP calls
        clean_dist = (query.get("district") or "").strip() or None
        keys_to_try = [f"MARKET#Rajasthan:{clean_dist}", "MARKET#Rajasthan:ALL"] if clean_dist else ["MARKET#Rajasthan:ALL"]
        for pk in keys_to_try:
            resp = table.get_item(Key={"pk": pk, "sk": "LATEST"})
            item = resp.get("Item")
            if item:
                clean = _from_dynamodb(item)
                payload = dict(clean.get("payload") or {})
                if _is_fresh_iso(clean.get("fetched_at_utc"), ref_now, MAX_MARKET_CACHE_HOURS) and payload:
                    if clean_dist and pk == "MARKET#Rajasthan:ALL" and payload.get("prices_retrieved"):
                        payload["requested_district"] = clean_dist
                        payload["scope"] = "rajasthan_wide"
                    return _json_response(200, payload)

        return _json_response(
            200,
            {
                "commodity": "Mustard",
                "source_name": "AGMARKNET (data.gov.in)",
                "official_url": AGMARKNET_PORTAL_URL,
                "status": "official_link_available",
                "reason_code": "no_persisted_market_data",
                "api_key_configured": False,
                "scope": "unavailable",
                "requested_district": clean_dist,
                "http_status": None,
                "checked_at_utc": ref_now.isoformat().replace("+00:00", "Z"),
                "prices_retrieved": False,
                "records": [],
                "highest_comparable": None,
                "message_en": (
                    "Persisted mandi price records are not populated yet. Open the official AGMARKNET portal "
                    "for dated Rajasthan prices."
                ),
                "message_hi": (
                    "अभी सर्वर डेटाबेस में मंडी भाव लोड नहीं हैं। ताज़ा राजस्थान भाव देखने के लिए आधिकारिक AGMARKNET पोर्टल खोलें।"
                ),
            },
        )

    if method == "GET" and path == "/api/alerts":
        mode = str(query.get("mode") or "ALL").upper()
        modes = ("LIVE", "REPLAY") if mode == "ALL" else (mode,)
        alerts: list[dict] = []
        for m in modes:
            if m == "TEST":
                continue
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
            for raw_item in res.get("Items", []):
                clean_item = _from_dynamodb(raw_item)
                if clean_item.get("assessment_state") in (
                    "COLD_SIGNAL_STRONG_AGREEMENT",
                    "COLD_SIGNAL_WITH_DISAGREEMENT",
                    "POSSIBLE_COLD_SPLIT_MODELS",
                ):
                    alerts.append(clean_item)
        return _json_response(200, {"mode_filter": mode, "count": len(alerts), "alerts": alerts})

    return _json_response(404, {"detail": "Not found"})


def lambda_handler(event: dict, context: Any) -> dict:
    import boto3

    table_name = os.environ["PALA_DYNAMODB_TABLE"]
    table = boto3.resource("dynamodb").Table(table_name)
    return handle_api_request(event, table=table)
