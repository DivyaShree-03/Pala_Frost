"""Deterministic uncertainty-aware 5.0 C screening engine matching local backend/app/weather/assessment.py."""
from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta, timezone

from pala_cloud.config import (
    CHURU_STATION,
    EXPERIMENTAL_THRESHOLD_C,
    FORECAST_MODELS,
    MAX_LIVE_FORECAST_AGE_HOURS,
    MODEL_DISPLAY_NAMES,
    expected_primary_observed_timestamps,
    is_in_primary_night_window,
    night_utc_bounds,
    night_window_label,
)

PRIMARY_MODEL_ID = "ecmwf_ifs025"

EXPERIMENTAL_DISCLOSURE = (
    "Experimental 5.0 °C air-temperature screening proxy only; NOT a validated mustard frost "
    "threshold or calibrated frost probability. Screen air temperature does not guarantee field-level "
    "canopy safety."
)


def parse_utc(raw: str) -> datetime:
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def expected_full_night_hours(target_night_date: date) -> tuple[str, ...]:
    """Return all 14 hourly UTC timestamps inside 18:00-08:00 IST (13:00Z D-1 .. 02:00Z D)."""
    start_utc, end_utc = night_utc_bounds(target_night_date)
    cur = start_utc.replace(minute=0, second=0, microsecond=0)
    if cur < start_utc:
        cur += timedelta(hours=1)
    out: list[str] = []
    while cur <= end_utc:
        if is_in_primary_night_window(cur, target_night_date):
            out.append(cur.isoformat().replace("+00:00", "Z"))
        cur += timedelta(hours=1)
    return tuple(out)


def _incomplete_or_stale_result(
    *,
    target_night_date: date,
    issues: list[str],
    fetched_iso: str | None,
    age_hours: float | None,
    ecmwf_full_min: float | None = None,
    ensemble_median_full_min: float | None = None,
    ecmwf_sampled_min: float | None = None,
    ensemble_median_sampled_min: float | None = None,
    spread_range: float | None = None,
    summaries: list[dict] | None = None,
) -> dict:
    start_utc, end_utc = night_utc_bounds(target_night_date)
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
        "state": "INCOMPLETE_OR_STALE_FORECAST",
        "cold_signal": "UNKNOWN",
        "agreement": "UNAVAILABLE",
        "uncertainty_level": "HIGH",
        "models_cross_threshold": False,
        "ecmwf_full_window_min_c": ecmwf_full_min,
        "ensemble_median_full_window_min_c": ensemble_median_full_min,
        "ecmwf_sampled_4hr_min_c": ecmwf_sampled_min,
        "ensemble_median_sampled_4hr_min_c": ensemble_median_sampled_min,
        "model_spread_range_c": spread_range,
        "model_summaries": summaries or [],
        "missing_or_stale_reasons": sorted(set(issues)),
        "fetched_at_utc": fetched_iso,
        "forecast_age_hours": age_hours,
        "headline": "Forecast incomplete or stale — cold risk unknown",
        "uncertainty_note": (
            "Required weather data is stale, missing, or incomplete across the 18:00–08:00 IST window. "
            "Missing or stale data must not be treated as low frost risk."
        ),
        "next_step": (
            "Refresh the forecast with an active connection and consult official IMD Jaipur advisories "
            "before making field decisions."
        ),
        "threshold_c": EXPERIMENTAL_THRESHOLD_C,
        "disclosure": EXPERIMENTAL_DISCLOSURE,
        "actionable_live_eligible": False,
    }


def assess_churu_night(
    *,
    target_night_date: date,
    forecast_points: list[dict],
    reference_now_utc: datetime | None = None,
    max_live_age_hours: float = MAX_LIVE_FORECAST_AGE_HOURS,
    is_validated_for_live_alerts: bool = False,
) -> dict:
    """Run deterministic, uncertainty-aware 5.0 C screening matching backend/app/weather/assessment.py."""
    now_utc = (reference_now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start_utc, end_utc = night_utc_bounds(target_night_date)
    full_hours = expected_full_night_hours(target_night_date)
    sampled_hours = expected_primary_observed_timestamps(target_night_date)

    indexed: dict[tuple[str, str], float] = {}
    fetch_times: list[datetime] = []
    issues: list[str] = []

    for pt in forecast_points:
        station_id = pt.get("station_id")
        if station_id is not None and station_id != CHURU_STATION.location_id:
            continue
        m_id = pt.get("model_id")
        if m_id not in FORECAST_MODELS:
            continue
        temp = pt.get("temperature_c")
        if (
            not isinstance(temp, (int, float))
            or isinstance(temp, bool)
            or not math.isfinite(temp)
            or temp < -60.0
            or temp > 65.0
        ):
            issues.append(f"non_finite_temp:{m_id}:{pt.get('valid_time_utc')}")
            continue
        try:
            v_dt = parse_utc(str(pt["valid_time_utc"]))
            f_dt = parse_utc(str(pt["fetched_at_utc"]))
        except (KeyError, TypeError, ValueError):
            issues.append(f"invalid_timestamp:{m_id}")
            continue
        if is_in_primary_night_window(v_dt, target_night_date):
            indexed[(m_id, v_dt.isoformat().replace("+00:00", "Z"))] = float(temp)
            fetch_times.append(f_dt)

    oldest_fetch = min(fetch_times) if fetch_times else None
    newest_fetch = max(fetch_times) if fetch_times else None
    age_hours: float | None = None
    if oldest_fetch is not None:
        age_hours = round((now_utc - oldest_fetch).total_seconds() / 3600.0, 2)
        if oldest_fetch > now_utc + timedelta(minutes=5):
            issues.append("future_fetched_timestamp")
        elif age_hours > max_live_age_hours:
            issues.append(f"stale_forecast:{age_hours:.1f}h_old_limit_{max_live_age_hours:.1f}h")
    else:
        issues.append("no_forecast_points_in_window")

    summaries: list[dict] = []
    full_hourly_by_model: dict[str, list[float]] = {}
    sampled_hourly_by_model: dict[str, list[float]] = {}

    for m_id in FORECAST_MODELS:
        full_vals: list[float] = []
        missing_full = 0
        for ts in full_hours:
            val = indexed.get((m_id, ts))
            if val is None:
                missing_full += 1
            else:
                full_vals.append(val)
        if missing_full > 0:
            issues.append(f"incomplete_model_window:{m_id}:missing_{missing_full}_of_{len(full_hours)}")
            continue

        sampled_vals: list[float] = []
        for ts in sampled_hours:
            s_val = indexed.get((m_id, ts))
            if s_val is not None:
                sampled_vals.append(s_val)
        sampled_min = min(sampled_vals) if len(sampled_vals) == len(sampled_hours) else None

        full_min = min(full_vals)
        full_hourly_by_model[m_id] = full_vals
        if sampled_min is not None:
            sampled_hourly_by_model[m_id] = sampled_vals
        summaries.append(
            {
                "model_id": m_id,
                "display_name": MODEL_DISPLAY_NAMES.get(m_id, m_id),
                "full_window_min_c": round(full_min, 2),
                "sampled_4hr_min_c": round(sampled_min, 2) if sampled_min is not None else None,
                "full_window_hours_count": len(full_vals),
                "at_or_below_threshold": full_min <= EXPERIMENTAL_THRESHOLD_C,
            }
        )

    has_primary = PRIMARY_MODEL_ID in full_hourly_by_model
    complete_seven = len(summaries) == len(FORECAST_MODELS)
    if not has_primary:
        issues.append(f"missing_primary_model:{PRIMARY_MODEL_ID}")

    fetched_iso = newest_fetch.isoformat().replace("+00:00", "Z") if newest_fetch else None
    ecmwf_full_min = round(min(full_hourly_by_model[PRIMARY_MODEL_ID]), 2) if has_primary else None
    ecmwf_sampled_min = (
        round(min(sampled_hourly_by_model[PRIMARY_MODEL_ID]), 2)
        if PRIMARY_MODEL_ID in sampled_hourly_by_model
        else None
    )

    if complete_seven:
        median_full_series = [
            statistics.median(full_hourly_by_model[m_id][idx] for m_id in FORECAST_MODELS)
            for idx in range(len(full_hours))
        ]
        ensemble_median_full_min: float | None = round(min(median_full_series), 2)
        if len(sampled_hourly_by_model) == len(FORECAST_MODELS):
            median_sampled_series = [
                statistics.median(sampled_hourly_by_model[m_id][idx] for m_id in FORECAST_MODELS)
                for idx in range(len(sampled_hours))
            ]
            ensemble_median_sampled_min: float | None = round(min(median_sampled_series), 2)
        else:
            ensemble_median_sampled_min = None
        all_mins = [s["full_window_min_c"] for s in summaries]
        spread_range: float | None = round(max(all_mins) - min(all_mins), 2)
    else:
        ensemble_median_full_min = None
        ensemble_median_sampled_min = None
        spread_range = None

    if issues or not complete_seven or not has_primary:
        return _incomplete_or_stale_result(
            target_night_date=target_night_date,
            issues=issues,
            fetched_iso=fetched_iso,
            age_hours=age_hours,
            ecmwf_full_min=ecmwf_full_min,
            ensemble_median_full_min=ensemble_median_full_min,
            ecmwf_sampled_min=ecmwf_sampled_min,
            ensemble_median_sampled_min=ensemble_median_sampled_min,
            spread_range=spread_range,
            summaries=summaries,
        )

    assert ecmwf_full_min is not None
    assert ensemble_median_full_min is not None
    assert spread_range is not None

    cold_models = [s for s in summaries if s["at_or_below_threshold"]]
    warm_models = [s for s in summaries if not s["at_or_below_threshold"]]
    cross_threshold = bool(cold_models and warm_models)

    if len(cold_models) == len(summaries):
        state = "COLD_SIGNAL_STRONG_AGREEMENT"
        cold_signal = "COLD_SIGNAL_DETECTED"
        agreement = "ALL_MODELS_BELOW_5C"
        uncertainty = "MODERATE" if spread_range < 3.0 else "ELEVATED"
        headline = f"Cold-weather signal: all 7 models forecast <= {EXPERIMENTAL_THRESHOLD_C:.1f} °C"
        uncertainty_note = (
            f"ECMWF minimum is {ecmwf_full_min:.1f} °C and 7-model ensemble median is "
            f"{ensemble_median_full_min:.1f} °C (model spread {spread_range:.1f} °C)."
        )
        next_step = (
            "Check official IMD Jaipur cold-wave/frost advisories and local KVK guidance; inspect "
            "exposed or low-lying mustard plots."
        )
        live_eligible = bool(is_validated_for_live_alerts)
    elif ecmwf_full_min <= EXPERIMENTAL_THRESHOLD_C or ensemble_median_full_min <= EXPERIMENTAL_THRESHOLD_C:
        state = "COLD_SIGNAL_WITH_DISAGREEMENT"
        cold_signal = "COLD_SIGNAL_DETECTED"
        agreement = "MODELS_CROSS_THRESHOLD"
        uncertainty = "HIGH"
        headline = (
            f"Cold-weather signal with model disagreement ({len(cold_models)}/7 models <= "
            f"{EXPERIMENTAL_THRESHOLD_C:.1f} °C)"
        )
        uncertainty_note = (
            f"Primary ECMWF ({ecmwf_full_min:.1f} °C) or ensemble median ({ensemble_median_full_min:.1f} °C) "
            f"reaches <= {EXPERIMENTAL_THRESHOLD_C:.1f} °C, while {len(warm_models)} model(s) stay warmer "
            f"(spread {spread_range:.1f} °C). Cold signal is retained despite disagreement."
        )
        next_step = (
            "Treat overnight conditions as potentially cold; monitor updated forecasts and check official "
            "IMD Jaipur / KVK advisories."
        )
        live_eligible = False
    elif cold_models:
        state = "POSSIBLE_COLD_SPLIT_MODELS"
        cold_signal = "POSSIBLE_COLD_SIGNAL"
        agreement = "MODELS_CROSS_THRESHOLD"
        uncertainty = "HIGH"
        cold_names = ", ".join(s["display_name"] for s in cold_models)
        headline = (
            f"Possible cold conditions with high uncertainty ({len(cold_models)}/7 models <= "
            f"{EXPERIMENTAL_THRESHOLD_C:.1f} °C)"
        )
        uncertainty_note = (
            f"ECMWF ({ecmwf_full_min:.1f} °C) and ensemble median ({ensemble_median_full_min:.1f} °C) "
            f"remain above {EXPERIMENTAL_THRESHOLD_C:.1f} °C, but {cold_names} forecast <= "
            f"{EXPERIMENTAL_THRESHOLD_C:.1f} °C (spread {spread_range:.1f} °C)."
        )
        next_step = (
            "Models disagree across the 5.0 °C threshold; re-check forecasts closer to evening and "
            "follow official IMD Jaipur advisories."
        )
        live_eligible = False
    else:
        state = "NO_COLD_SIGNAL_ABOVE_5C"
        cold_signal = "NO_SIGNAL_ABOVE_5C"
        agreement = "ALL_MODELS_ABOVE_5C"
        uncertainty = "MODERATE" if spread_range < 3.0 else "ELEVATED"
        headline = f"No <= {EXPERIMENTAL_THRESHOLD_C:.1f} °C air-temperature signal in available forecasts"
        uncertainty_note = (
            f"All 7 models stay above {EXPERIMENTAL_THRESHOLD_C:.1f} °C (ECMWF {ecmwf_full_min:.1f} °C, "
            f"median {ensemble_median_full_min:.1f} °C, spread {spread_range:.1f} °C). Ground frost is "
            "not guaranteed to be impossible."
        )
        next_step = (
            "Continue routine monitoring and check official IMD Jaipur advisories if clear calm nights develop."
        )
        live_eligible = False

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
        "agreement": agreement,
        "uncertainty_level": uncertainty,
        "models_cross_threshold": cross_threshold,
        "ecmwf_full_window_min_c": ecmwf_full_min,
        "ensemble_median_full_window_min_c": ensemble_median_full_min,
        "ecmwf_sampled_4hr_min_c": ecmwf_sampled_min,
        "ensemble_median_sampled_4hr_min_c": ensemble_median_sampled_min,
        "model_spread_range_c": spread_range,
        "model_summaries": summaries,
        "missing_or_stale_reasons": [],
        "fetched_at_utc": fetched_iso,
        "forecast_age_hours": age_hours,
        "headline": headline,
        "uncertainty_note": uncertainty_note,
        "next_step": next_step,
        "threshold_c": EXPERIMENTAL_THRESHOLD_C,
        "disclosure": EXPERIMENTAL_DISCLOSURE,
        "actionable_live_eligible": live_eligible,
    }


def revalidate_persisted_assessment(
    assessment: dict | None,
    *,
    target_night_date: date,
    reference_now_utc: datetime | None = None,
    max_live_age_hours: float = MAX_LIVE_FORECAST_AGE_HOURS,
) -> dict:
    """Enforce the 12-hour freshness and night-window guard when reading persisted assessments."""
    now_utc = (reference_now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not assessment or not isinstance(assessment, dict):
        return _incomplete_or_stale_result(
            target_night_date=target_night_date,
            issues=["no_persisted_forecast"],
            fetched_iso=None,
            age_hours=None,
        )

    fetched_raw = assessment.get("fetched_at_utc")
    if not fetched_raw:
        return _incomplete_or_stale_result(
            target_night_date=target_night_date,
            issues=["missing_fetched_timestamp"],
            fetched_iso=None,
            age_hours=None,
        )

    try:
        fetched_dt = parse_utc(str(fetched_raw))
    except (TypeError, ValueError):
        return _incomplete_or_stale_result(
            target_night_date=target_night_date,
            issues=["invalid_fetched_timestamp"],
            fetched_iso=None,
            age_hours=None,
        )

    age_hours = round((now_utc - fetched_dt).total_seconds() / 3600.0, 2)
    issues: list[str] = list(assessment.get("missing_or_stale_reasons") or [])
    if fetched_dt > now_utc + timedelta(minutes=5):
        issues.append("future_fetched_timestamp")
    elif age_hours > max_live_age_hours:
        issues.append(f"stale_persisted_forecast:{age_hours:.1f}h_old_limit_{max_live_age_hours:.1f}h")

    if assessment.get("night_date") != target_night_date.isoformat():
        issues.append(
            f"night_window_mismatch:{assessment.get('night_date')}_expected_{target_night_date.isoformat()}"
        )

    if issues or assessment.get("state") == "INCOMPLETE_OR_STALE_FORECAST":
        return _incomplete_or_stale_result(
            target_night_date=target_night_date,
            issues=issues or ["incomplete_persisted_forecast"],
            fetched_iso=fetched_dt.isoformat().replace("+00:00", "Z"),
            age_hours=age_hours,
            ecmwf_full_min=assessment.get("ecmwf_full_window_min_c"),
            ensemble_median_full_min=assessment.get("ensemble_median_full_window_min_c"),
            ecmwf_sampled_min=assessment.get("ecmwf_sampled_4hr_min_c"),
            ensemble_median_sampled_min=assessment.get("ensemble_median_sampled_4hr_min_c"),
            spread_range=assessment.get("model_spread_range_c"),
            summaries=assessment.get("model_summaries") or [],
        )

    out = dict(assessment)
    out["forecast_age_hours"] = age_hours
    out["actionable_live_eligible"] = False
    return out
