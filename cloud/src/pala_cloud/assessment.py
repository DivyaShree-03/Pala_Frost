"""Deterministic uncertainty-aware 5.0 C screening engine for Pala V2 AWS Lambda."""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta, timezone

from pala_cloud.config import (
    CHURU_STATION,
    EXPERIMENTAL_THRESHOLD_C,
    FORECAST_MODELS,
    night_utc_bounds,
    night_window_label,
)

MAX_LIVE_FORECAST_AGE_HOURS = 12.0
PRIMARY_MODEL_ID = "ecmwf_ifs025"


def _parse_utc(raw: str) -> datetime:
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _expected_full_night_hours(target_night_date: date) -> tuple[str, ...]:
    start_utc, end_utc = night_utc_bounds(target_night_date)
    cur = start_utc.replace(minute=0, second=0, microsecond=0)
    if cur < start_utc:
        cur += timedelta(hours=1)
    out: list[str] = []
    while cur <= end_utc:
        if start_utc <= cur <= end_utc and not (cur.hour == 3 and cur.minute == 0):
            out.append(cur.isoformat().replace("+00:00", "Z"))
        cur += timedelta(hours=1)
    return tuple(out)


def assess_churu_night(
    *,
    target_night_date: date,
    forecast_points: list[dict],
    reference_now_utc: datetime | None = None,
    is_validated_for_live_alerts: bool = False,
) -> dict:
    """Assess Churu 14-hour night window while preserving missing/stale/disagreement guards."""
    now_utc = (reference_now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start_utc, end_utc = night_utc_bounds(target_night_date)
    full_hours = _expected_full_night_hours(target_night_date)

    indexed: dict[tuple[str, str], float] = {}
    fetch_times: list[datetime] = []
    issues: list[str] = []

    for pt in forecast_points:
        m_id = pt.get("model_id")
        temp = pt.get("temperature_c")
        if m_id not in FORECAST_MODELS:
            continue
        if not isinstance(temp, (int, float)) or not math.isfinite(temp) or temp < -60.0 or temp > 65.0:
            issues.append(f"non_finite_temp:{m_id}")
            continue
        try:
            v_dt = _parse_utc(str(pt["valid_time_utc"]))
            f_dt = _parse_utc(str(pt["fetched_at_utc"]))
        except (KeyError, TypeError, ValueError):
            issues.append(f"invalid_timestamp:{m_id}")
            continue
        if start_utc <= v_dt <= end_utc and not (v_dt.hour == 3 and v_dt.minute == 0):
            indexed[(m_id, v_dt.isoformat().replace("+00:00", "Z"))] = float(temp)
            fetch_times.append(f_dt)

    oldest_fetch = min(fetch_times) if fetch_times else None
    newest_fetch = max(fetch_times) if fetch_times else None
    age_hours: float | None = None
    if oldest_fetch is not None:
        age_hours = round((now_utc - oldest_fetch).total_seconds() / 3600.0, 2)
        if oldest_fetch > now_utc + timedelta(minutes=5):
            issues.append("future_fetched_timestamp")
        elif age_hours > MAX_LIVE_FORECAST_AGE_HOURS:
            issues.append(f"stale_forecast:{age_hours:.1f}h")
    else:
        issues.append("no_forecast_points_in_window")

    model_mins: dict[str, float] = {}
    for m_id in FORECAST_MODELS:
        vals: list[float] = []
        missing = 0
        for ts in full_hours:
            val = indexed.get((m_id, ts))
            if val is None:
                missing += 1
            else:
                vals.append(val)
        if missing > 0:
            issues.append(f"incomplete_model:{m_id}:missing_{missing}")
            continue
        model_mins[m_id] = round(min(vals), 2)

    ecmwf_min = model_mins.get(PRIMARY_MODEL_ID)
    med_min = round(statistics.median(model_mins.values()), 2) if len(model_mins) == len(FORECAST_MODELS) else None
    spread = (
        round(max(model_mins.values()) - min(model_mins.values()), 2)
        if len(model_mins) == len(FORECAST_MODELS)
        else None
    )

    cross_threshold = False
    if len(model_mins) == len(FORECAST_MODELS):
        cold_models = [m for m, v in model_mins.items() if v <= EXPERIMENTAL_THRESHOLD_C]
        warm_models = [m for m, v in model_mins.items() if v > EXPERIMENTAL_THRESHOLD_C]
        cross_threshold = bool(cold_models and warm_models)

    if issues or ecmwf_min is None or med_min is None:
        state = "INCOMPLETE_OR_STALE_FORECAST"
        cold_signal = "INCOMPLETE_OR_STALE"
    elif ecmwf_min <= EXPERIMENTAL_THRESHOLD_C and not cross_threshold:
        state = "COLD_SIGNAL_STRONG_AGREEMENT"
        cold_signal = "COLD_SIGNAL"
    elif ecmwf_min <= EXPERIMENTAL_THRESHOLD_C and cross_threshold:
        state = "COLD_SIGNAL_WITH_DISAGREEMENT"
        cold_signal = "COLD_SIGNAL_DISAGREE"
    elif cross_threshold:
        state = "POSSIBLE_COLD_SPLIT_MODELS"
        cold_signal = "POSSIBLE_COLD_UNCERTAIN"
    else:
        state = "NO_COLD_SIGNAL_ABOVE_5C"
        cold_signal = "NO_STRONG_COLD_BELOW_5C"

    return {
        "station_id": CHURU_STATION.location_id,
        "station_name": CHURU_STATION.name,
        "wmo_id": "42170",
        "validation_status": CHURU_STATION.validation_status,
        "night_date": target_night_date.isoformat(),
        "night_window_ist": night_window_label(target_night_date),
        "night_window_start_utc": start_utc.isoformat().replace("+00:00", "Z"),
        "night_window_end_utc": end_utc.isoformat().replace("+00:00", "Z"),
        "data_mode": "LIVE",
        "state": state,
        "cold_signal": cold_signal,
        "models_cross_threshold": cross_threshold,
        "ecmwf_full_window_min_c": ecmwf_min,
        "ensemble_median_full_window_min_c": med_min,
        "model_spread_range_c": spread,
        "missing_or_stale_reasons": issues,
        "fetched_at_utc": newest_fetch.isoformat().replace("+00:00", "Z") if newest_fetch else None,
        "forecast_age_hours": age_hours,
        "threshold_c": EXPERIMENTAL_THRESHOLD_C,
        "actionable_live_eligible": bool(is_validated_for_live_alerts),
    }
