"""Authorized backend processor (WeatherAssessmentFunction) persisting weather, alerts, and market snapshots to DynamoDB."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from pala_cloud.assessment import assess_churu_night
from pala_cloud.config import (
    CHURU_STATION,
    PILOT_LOCATIONS,
    current_ist_night_date,
)
from pala_cloud.market import fetch_market_prices
from pala_cloud.open_meteo import fetch_churu_seven_models, fetch_point_weather


def _to_dynamodb_value(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_dynamodb_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_dynamodb_value(v) for v in obj]
    return obj


def run_churu_weather_job(
    *,
    table: Any,
    seven_model_fetcher: Callable[..., tuple[list[dict], list[dict[str, str]]]] = fetch_churu_seven_models,
    point_weather_fetcher: Callable[..., dict] = fetch_point_weather,
    market_fetcher: Callable[..., dict] | None = None,
    now_utc: datetime | None = None,
    include_pilots: bool = True,
    include_market: bool = True,
) -> dict:
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    target_night = current_ist_night_date(ref_now)
    ttl_epoch = int((ref_now + timedelta(days=14)).timestamp())
    market_ttl_epoch = int((ref_now + timedelta(hours=24)).timestamp())

    # 1. Churu 7-model forecast & assessment
    points, fetch_errors = seven_model_fetcher(
        latitude=CHURU_STATION.latitude,
        longitude=CHURU_STATION.longitude,
    )
    current_weather: dict | None = None
    try:
        current_weather = point_weather_fetcher(
            latitude=CHURU_STATION.latitude,
            longitude=CHURU_STATION.longitude,
            target_night_date=target_night,
        )
    except Exception:
        current_weather = None

    assessment = assess_churu_night(
        target_night_date=target_night,
        forecast_points=points,
        reference_now_utc=ref_now,
        is_validated_for_live_alerts=False,
    )

    churu_cur_temp = current_weather["current_temperature_c"] if current_weather else None
    churu_cur_time = current_weather["current_observed_time_utc"] if current_weather else None

    snapshot_item = _to_dynamodb_value(
        {
            "pk": f"ASSESSMENT#{CHURU_STATION.location_id}",
            "sk": f"NIGHT#{target_night.isoformat()}",
            "assessment": assessment,
            "current_temperature_c": churu_cur_temp,
            "current_observed_time_utc": churu_cur_time,
            "fetch_errors": fetch_errors,
            "updated_at_utc": ref_now.isoformat().replace("+00:00", "Z"),
            "expires_at": ttl_epoch,
        }
    )
    table.put_item(Item=snapshot_item)

    # 2. Idempotent non-actionable LIVE informational inbox entry (deduplicated per night & mode)
    alert_item = _to_dynamodb_value(
        {
            "pk": f"ALERT#LIVE#{CHURU_STATION.location_id}",
            "sk": f"NIGHT#{target_night.isoformat()}",
            "alert_id": f"LIVE:{CHURU_STATION.location_id}:{target_night.isoformat()}",
            "location_id": CHURU_STATION.location_id,
            "location_name": CHURU_STATION.name,
            "assessment_state": assessment["state"],
            "night_window_ist": assessment["night_window_ist"],
            "created_at_utc": ref_now.isoformat().replace("+00:00", "Z"),
            "is_read": False,
            "data_mode": "LIVE",
            "actionable": False,
            "expires_at": ttl_epoch,
        }
    )
    alert_created = False
    try:
        table.put_item(
            Item=alert_item,
            ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)",
        )
        alert_created = True
    except Exception as exc:
        err_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        if err_code != "ConditionalCheckFailedException":
            raise

    # 3. Pilot locations weather snapshots (so public GET never fetches upstream)
    pilot_saved = 0
    if include_pilots:
        for loc in PILOT_LOCATIONS:
            try:
                if loc.location_id == CHURU_STATION.location_id and current_weather is not None:
                    pw = current_weather
                else:
                    pw = point_weather_fetcher(
                        latitude=loc.latitude,
                        longitude=loc.longitude,
                        target_night_date=target_night,
                    )
                table.put_item(
                    Item=_to_dynamodb_value(
                        {
                            "pk": f"PILOT_WEATHER#{loc.location_id}",
                            "sk": f"NIGHT#{target_night.isoformat()}",
                            "location_id": loc.location_id,
                            "location_name": loc.name,
                            "district": loc.district,
                            "night_date": target_night.isoformat(),
                            "assessment_available": loc.location_id == CHURU_STATION.location_id,
                            "current_temperature_c": pw.get("current_temperature_c"),
                            "current_observed_time_utc": pw.get("current_observed_time_utc"),
                            "tonight_min_c": pw.get("tonight_min_c"),
                            "fetched_at_utc": pw.get("fetched_at_utc") or ref_now.isoformat().replace("+00:00", "Z"),
                            "source": pw.get("source", "Open-Meteo ECMWF IFS"),
                            "expires_at": ttl_epoch,
                        }
                    )
                )
                pilot_saved += 1
            except Exception:
                continue

    # 4. Bounded AGMARKNET market ingestion into DynamoDB (server-side API key only)
    market_saved = 0
    if include_market:
        m_fn = market_fetcher or fetch_market_prices
        seen_districts: list[str | None] = [None]
        for loc in PILOT_LOCATIONS:
            if loc.district not in seen_districts:
                seen_districts.append(loc.district)
        for dist in seen_districts:
            try:
                m_res = m_fn(district=dist)
                # Store verified records or honest non-secret diagnostic status
                scope_key = dist or "ALL"
                table.put_item(
                    Item=_to_dynamodb_value(
                        {
                            "pk": f"MARKET#Rajasthan:{scope_key}",
                            "sk": "LATEST",
                            "payload": m_res,
                            "fetched_at_utc": m_res.get("checked_at_utc") or ref_now.isoformat().replace("+00:00", "Z"),
                            "expires_at": market_ttl_epoch,
                        }
                    )
                )
                market_saved += 1
            except Exception:
                continue

    return {
        "ok": True,
        "night_date": target_night.isoformat(),
        "state": assessment["state"],
        "alert_created": alert_created,
        "pilot_saved_count": pilot_saved,
        "market_saved_count": market_saved,
        "fetch_errors_count": len(fetch_errors),
    }


def lambda_handler(event: dict, context: Any) -> dict:
    import boto3

    table_name = os.environ["PALA_DYNAMODB_TABLE"]
    table = boto3.resource("dynamodb").Table(table_name)
    result = run_churu_weather_job(table=table)
    return {"statusCode": 200, "body": json.dumps(result)}
