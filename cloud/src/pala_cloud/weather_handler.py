"""Authorized backend processor (WeatherAssessmentFunction) with bounded execution budget."""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from pala_cloud.assessment import assess_churu_night, parse_utc
from pala_cloud.config import (
    CHURU_STATION,
    MAX_LIVE_FORECAST_AGE_HOURS,
    PILOT_LOCATIONS,
    current_ist_night_date,
)
from pala_cloud.market import fetch_market_prices, fetch_rajasthan_market_bundle
from pala_cloud.open_meteo import fetch_churu_seven_models, fetch_point_weather


COLD_SIGNAL_STATES = frozenset(
    {
        "COLD_SIGNAL_STRONG_AGREEMENT",
        "COLD_SIGNAL_WITH_DISAGREEMENT",
        "POSSIBLE_COLD_SPLIT_MODELS",
    }
)
MARKET_CACHE_FRESH_HOURS = 12.0


def _is_fresh_ts(raw_iso: Any, now_utc: datetime, max_hours: float = MAX_LIVE_FORECAST_AGE_HOURS) -> bool:
    if not raw_iso:
        return False
    try:
        dt = parse_utc(str(raw_iso))
    except (TypeError, ValueError):
        return False
    age_h = (now_utc - dt).total_seconds() / 3600.0
    return -0.1 <= age_h <= max_hours


def _is_fresh_market_cache(item: dict | None, now_utc: datetime) -> bool:
    if not item or not isinstance(item, dict):
        return False
    payload = item.get("payload") or {}
    if not payload.get("prices_retrieved"):
        return False
    return _is_fresh_ts(item.get("fetched_at_utc"), now_utc, MARKET_CACHE_FRESH_HOURS)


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
    market_bundle_fetcher: Callable[..., dict[str, dict]] | None = None,
    now_utc: datetime | None = None,
    include_pilots: bool = True,
    include_market: bool = True,
    force_refresh_market: bool = False,
    job_budget_seconds: float = 95.0,
) -> dict:
    job_started = time.monotonic()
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

    # 2. Eligible informational LIVE cold-night entry only (never for warm, stale, or incomplete).
    #    Earlier non-cold assessments never block a subsequent genuine cold signal for the same night,
    #    while deduplicating once a cold signal for (location, night_date) exists.
    alert_created = False
    is_eligible_cold = (
        assessment["state"] in COLD_SIGNAL_STATES
        and not assessment.get("missing_or_stale_reasons")
        and _is_fresh_ts(assessment.get("fetched_at_utc"), ref_now)
    )
    if is_eligible_cold:
        alert_item = _to_dynamodb_value(
            {
                "pk": f"ALERT#LIVE#{CHURU_STATION.location_id}",
                "sk": f"NIGHT#{target_night.isoformat()}",
                "alert_id": f"LIVE:{CHURU_STATION.location_id}:{target_night.isoformat()}",
                "location_id": CHURU_STATION.location_id,
                "location_name": CHURU_STATION.name,
                "assessment_state": assessment["state"],
                "models_cross_threshold": bool(assessment.get("models_cross_threshold")),
                "night_window_ist": assessment["night_window_ist"],
                "created_at_utc": ref_now.isoformat().replace("+00:00", "Z"),
                "is_read": False,
                "data_mode": "LIVE",
                "actionable": False,
                "expires_at": ttl_epoch,
            }
        )
        try:
            table.put_item(
                Item=alert_item,
                ConditionExpression="attribute_not_exists(pk) OR assessment_state IN (:warm, :stale)",
                ExpressionAttributeValues={
                    ":warm": "NO_COLD_SIGNAL_ABOVE_5C",
                    ":stale": "INCOMPLETE_OR_STALE_FORECAST",
                },
            )
            alert_created = True
        except Exception as exc:
            err_code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if err_code != "ConditionalCheckFailedException":
                raise

    # 3. Pilot locations weather snapshots in parallel (bounded by remaining budget)
    pilot_saved = 0
    if include_pilots and (time.monotonic() - job_started) < job_budget_seconds:
        with ThreadPoolExecutor(max_workers=len(PILOT_LOCATIONS)) as pool:
            fut_map = {}
            for loc in PILOT_LOCATIONS:
                if loc.location_id == CHURU_STATION.location_id and current_weather is not None:
                    continue
                fut = pool.submit(
                    point_weather_fetcher,
                    latitude=loc.latitude,
                    longitude=loc.longitude,
                    target_night_date=target_night,
                )
                fut_map[fut] = loc

            pilot_results: dict[str, dict] = {}
            if current_weather is not None:
                pilot_results[CHURU_STATION.location_id] = current_weather
            for fut in as_completed(fut_map):
                loc = fut_map[fut]
                try:
                    pilot_results[loc.location_id] = fut.result()
                except Exception:
                    continue

        for loc in PILOT_LOCATIONS:
            pw = pilot_results.get(loc.location_id)
            if not pw:
                continue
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

    # 4. Bounded AGMARKNET market ingestion into DynamoDB, skipping when fresh market cache exists
    market_saved = 0
    market_skipped_cached = False
    remaining_budget = job_budget_seconds - (time.monotonic() - job_started)
    if include_market and remaining_budget > 5.0:
        if not force_refresh_market:
            existing_market = table.get_item(
                Key={"pk": "MARKET#Rajasthan:ALL", "sk": "LATEST"}
            ).get("Item")
            if _is_fresh_market_cache(existing_market, ref_now):
                market_skipped_cached = True

        if not market_skipped_cached:
            unique_districts: list[str] = []
            for loc in PILOT_LOCATIONS:
                if loc.district not in unique_districts:
                    unique_districts.append(loc.district)

            bundle: dict[str, dict] = {}
            if market_bundle_fetcher is not None:
                bundle = market_bundle_fetcher(
                    districts=unique_districts,
                    budget_seconds=min(25.0, max(5.0, remaining_budget - 5.0)),
                )
            elif market_fetcher is not None:
                for scope_key in [None, *unique_districts]:
                    if (time.monotonic() - job_started) >= job_budget_seconds:
                        break
                    try:
                        bundle[scope_key or "ALL"] = market_fetcher(district=scope_key)
                    except Exception:
                        continue
            else:
                bundle = fetch_rajasthan_market_bundle(
                    districts=unique_districts,
                    budget_seconds=min(25.0, max(5.0, remaining_budget - 5.0)),
                )

            for scope_key, m_res in bundle.items():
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

    elapsed_s = round(time.monotonic() - job_started, 2)
    return {
        "ok": True,
        "night_date": target_night.isoformat(),
        "state": assessment["state"],
        "alert_created": alert_created,
        "pilot_saved_count": pilot_saved,
        "market_saved_count": market_saved,
        "market_skipped_cached": market_skipped_cached,
        "fetch_errors_count": len(fetch_errors),
        "elapsed_seconds": elapsed_s,
    }


def lambda_handler(event: dict, context: Any) -> dict:
    import boto3

    table_name = os.environ["PALA_DYNAMODB_TABLE"]
    table = boto3.resource("dynamodb").Table(table_name)
    result = run_churu_weather_job(table=table)
    return {"statusCode": 200, "body": json.dumps(result)}
