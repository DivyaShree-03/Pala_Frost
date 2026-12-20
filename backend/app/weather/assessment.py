"""T04 uncertainty-aware experimental cold-weather screening engine."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from app.weather.ingestion import (
    ForecastPoint,
    expected_primary_observed_timestamps,
    is_in_primary_night_window,
    night_utc_bounds,
)
from app.weather.stations import FORECAST_MODELS, MODEL_MAP, WeatherStation

EXPERIMENTAL_THRESHOLD_C = 5.0
MAX_LIVE_FORECAST_AGE_HOURS = 12.0
PRIMARY_MODEL_ID = "ecmwf_ifs025"

AssessmentState = Literal[
    "COLD_SIGNAL_STRONG_AGREEMENT",
    "COLD_SIGNAL_WITH_DISAGREEMENT",
    "POSSIBLE_COLD_SPLIT_MODELS",
    "NO_COLD_SIGNAL_ABOVE_5C",
    "INCOMPLETE_OR_STALE_FORECAST",
]
DataMode = Literal["LIVE", "REPLAY", "TEST"]
UncertaintyLevel = Literal["MODERATE", "ELEVATED", "HIGH"]

EXPERIMENTAL_DISCLOSURE = (
    "Experimental 5.0 °C air-temperature screening proxy only; NOT a validated mustard frost "
    "threshold or calibrated frost probability. Screen air temperature does not guarantee field-level "
    "canopy safety."
)


@dataclass(frozen=True)
class ModelWindowSummary:
    model_id: str
    display_name: str
    full_window_min_c: float
    sampled_4hr_min_c: float | None
    full_window_hours_count: int
    at_or_below_threshold: bool
    init_time_utc: str | None
    assumed_available_utc: str | None


@dataclass(frozen=True)
class AssessmentResult:
    station_id: str
    station_name: str
    wmo_id: str
    validation_status: str
    night_date: str
    night_window_ist: str
    night_window_start_utc: str
    night_window_end_utc: str
    data_mode: DataMode
    state: AssessmentState
    cold_signal: str
    agreement: str
    uncertainty_level: UncertaintyLevel
    models_cross_threshold: bool
    ecmwf_full_window_min_c: float | None
    ensemble_median_full_window_min_c: float | None
    ecmwf_sampled_4hr_min_c: float | None
    ensemble_median_sampled_4hr_min_c: float | None
    model_spread_range_c: float | None
    model_summaries: tuple[ModelWindowSummary, ...]
    missing_or_stale_reasons: tuple[str, ...]
    fetched_at_utc: str | None
    forecast_age_hours: float | None
    headline: str
    uncertainty_note: str
    next_step: str
    threshold_c: float
    disclosure: str
    actionable_live_eligible: bool


def expected_full_night_utc_timestamps(target_night_date: date) -> tuple[str, ...]:
    """Return all 14 hourly UTC timestamps inside 18:00-08:00 IST (13:00Z D-1 .. 02:00Z D)."""
    start_utc, end_utc = night_utc_bounds(target_night_date)
    # First exact top-of-hour UTC >= 12:30 UTC is 13:00 UTC; last <= 02:30 UTC is 02:00 UTC.
    cur = start_utc.replace(minute=0, second=0, microsecond=0)
    if cur < start_utc:
        cur += timedelta(hours=1)
    out: list[str] = []
    while cur <= end_utc:
        if is_in_primary_night_window(cur, target_night_date):
            out.append(cur.isoformat().replace("+00:00", "Z"))
        cur += timedelta(hours=1)
    return tuple(out)


def _parse_utc(raw: str) -> datetime:
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assess_night_forecast(
    *,
    station: WeatherStation,
    validation_status: str,
    target_night_date: date,
    forecast_points: list[ForecastPoint],
    data_mode: DataMode,
    reference_now_utc: datetime | None = None,
    max_live_age_hours: float = MAX_LIVE_FORECAST_AGE_HOURS,
    is_validated_for_live_alerts: bool = False,
) -> AssessmentResult:
    """Run deterministic, uncertainty-aware experimental cold-weather screening."""
    now_utc = (reference_now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start_utc, end_utc = night_utc_bounds(target_night_date)
    prev_day = target_night_date - timedelta(days=1)
    window_label_ist = f"{prev_day.isoformat()} 18:00 IST – {target_night_date.isoformat()} 08:00 IST"
    full_hours = expected_full_night_utc_timestamps(target_night_date)
    sampled_hours = expected_primary_observed_timestamps(target_night_date)
    model_ids = tuple(m.model_id for m in FORECAST_MODELS)

    # Index valid finite points for this station & window
    indexed: dict[tuple[str, str], ForecastPoint] = {}
    fetch_times: list[datetime] = []
    malformed_reasons: list[str] = []

    for p in forecast_points:
        if p.station_id != station.station_id:
            continue
        if p.model_id not in MODEL_MAP:
            continue
        if not math.isfinite(p.temperature_c) or p.temperature_c < -60.0 or p.temperature_c > 65.0:
            malformed_reasons.append(f"non_finite_temp:{p.model_id}:{p.valid_time_utc}")
            continue
        try:
            v_dt = _parse_utc(p.valid_time_utc)
            f_dt = _parse_utc(p.fetched_at_utc)
        except (ValueError, TypeError):
            malformed_reasons.append(f"invalid_timestamp:{p.model_id}")
            continue
        if is_in_primary_night_window(v_dt, target_night_date):
            ts_norm = v_dt.isoformat().replace("+00:00", "Z")
            indexed[(p.model_id, ts_norm)] = p
            fetch_times.append(f_dt)

    # Check freshness for LIVE mode
    issues: list[str] = list(malformed_reasons)
    oldest_fetch: datetime | None = min(fetch_times) if fetch_times else None
    newest_fetch: datetime | None = max(fetch_times) if fetch_times else None
    age_hours: float | None = None
    if oldest_fetch is not None:
        age_hours = round((now_utc - oldest_fetch).total_seconds() / 3600.0, 2)
        if data_mode == "LIVE":
            if oldest_fetch > now_utc + timedelta(minutes=5):
                issues.append("future_fetched_timestamp")
            elif age_hours > max_live_age_hours:
                issues.append(f"stale_forecast:{age_hours:.1f}h_old_limit_{max_live_age_hours:.1f}h")
    else:
        issues.append("no_forecast_points_in_window")

    # Build per-model window summaries, checking completeness across full 14-hour window
    summaries: list[ModelWindowSummary] = []
    full_hourly_by_model: dict[str, list[float]] = {}
    sampled_hourly_by_model: dict[str, list[float]] = {}

    for m_id in model_ids:
        full_vals: list[float] = []
        missing_full = 0
        init_t: str | None = None
        avail_t: str | None = None
        for ts in full_hours:
            fp = indexed.get((m_id, ts))
            if fp is None:
                missing_full += 1
            else:
                full_vals.append(fp.temperature_c)
                if init_t is None and fp.init_time_utc:
                    init_t = fp.init_time_utc
                if avail_t is None and fp.assumed_available_utc:
                    avail_t = fp.assumed_available_utc

        if missing_full > 0:
            issues.append(f"incomplete_model_window:{m_id}:missing_{missing_full}_of_{len(full_hours)}")
            continue

        sampled_vals: list[float] = []
        for ts in sampled_hours:
            fp = indexed.get((m_id, ts))
            if fp is not None:
                sampled_vals.append(fp.temperature_c)
        sampled_min = min(sampled_vals) if len(sampled_vals) == len(sampled_hours) else None

        full_min = min(full_vals)
        full_hourly_by_model[m_id] = full_vals
        if sampled_min is not None:
            sampled_hourly_by_model[m_id] = sampled_vals
        summaries.append(
            ModelWindowSummary(
                model_id=m_id,
                display_name=MODEL_MAP[m_id].display_name,
                full_window_min_c=round(full_min, 2),
                sampled_4hr_min_c=round(sampled_min, 2) if sampled_min is not None else None,
                full_window_hours_count=len(full_vals),
                at_or_below_threshold=(full_min <= EXPERIMENTAL_THRESHOLD_C),
                init_time_utc=init_t,
                assumed_available_utc=avail_t,
            )
        )

    # Check if we have a complete 7-model set and fresh data
    has_primary = PRIMARY_MODEL_ID in full_hourly_by_model
    complete_seven = len(summaries) == len(model_ids)
    if not has_primary:
        issues.append(f"missing_primary_model:{PRIMARY_MODEL_ID}")

    fetched_iso = newest_fetch.isoformat().replace("+00:00", "Z") if newest_fetch else None

    # Compute available metrics even if incomplete (for transparency), but FAIL-CLOSED on state
    ecmwf_full_min = (
        round(min(full_hourly_by_model[PRIMARY_MODEL_ID]), 2) if has_primary else None
    )
    ecmwf_sampled_min = (
        round(min(sampled_hourly_by_model[PRIMARY_MODEL_ID]), 2)
        if PRIMARY_MODEL_ID in sampled_hourly_by_model
        else None
    )

    if complete_seven:
        median_full_series = [
            statistics.median(full_hourly_by_model[m_id][idx] for m_id in model_ids)
            for idx in range(len(full_hours))
        ]
        ensemble_median_full_min = round(min(median_full_series), 2)
        if len(sampled_hourly_by_model) == len(model_ids):
            median_sampled_series = [
                statistics.median(sampled_hourly_by_model[m_id][idx] for m_id in model_ids)
                for idx in range(len(sampled_hours))
            ]
            ensemble_median_sampled_min: float | None = round(min(median_sampled_series), 2)
        else:
            ensemble_median_sampled_min = None
        all_mins = [s.full_window_min_c for s in summaries]
        spread_range: float | None = round(max(all_mins) - min(all_mins), 2)
    else:
        ensemble_median_full_min = None
        ensemble_median_sampled_min = None
        spread_range = None

    if issues or not complete_seven or not has_primary:
        return AssessmentResult(
            station_id=station.station_id,
            station_name=station.name,
            wmo_id=station.wmo_id,
            validation_status=validation_status,
            night_date=target_night_date.isoformat(),
            night_window_ist=window_label_ist,
            night_window_start_utc=start_utc.isoformat().replace("+00:00", "Z"),
            night_window_end_utc=end_utc.isoformat().replace("+00:00", "Z"),
            data_mode=data_mode,
            state="INCOMPLETE_OR_STALE_FORECAST",
            cold_signal="UNKNOWN",
            agreement="UNAVAILABLE",
            uncertainty_level="HIGH",
            models_cross_threshold=False,
            ecmwf_full_window_min_c=ecmwf_full_min,
            ensemble_median_full_window_min_c=ensemble_median_full_min,
            ecmwf_sampled_4hr_min_c=ecmwf_sampled_min,
            ensemble_median_sampled_4hr_min_c=ensemble_median_sampled_min,
            model_spread_range_c=spread_range,
            model_summaries=tuple(summaries),
            missing_or_stale_reasons=tuple(sorted(set(issues))),
            fetched_at_utc=fetched_iso,
            forecast_age_hours=age_hours,
            headline="Forecast incomplete or stale — cold risk unknown",
            uncertainty_note=(
                "Required weather data is stale, missing, or incomplete across the 18:00–08:00 IST window. "
                "Missing or stale data must not be treated as low frost risk."
            ),
            next_step=(
                "Refresh the forecast with an active connection and consult official IMD Jaipur advisories "
                "before making field decisions."
            ),
            threshold_c=EXPERIMENTAL_THRESHOLD_C,
            disclosure=EXPERIMENTAL_DISCLOSURE,
            actionable_live_eligible=False,
        )

    assert ecmwf_full_min is not None
    assert ensemble_median_full_min is not None
    assert spread_range is not None

    cold_models = [s for s in summaries if s.at_or_below_threshold]
    warm_models = [s for s in summaries if not s.at_or_below_threshold]
    cross_threshold = bool(cold_models and warm_models)

    if len(cold_models) == len(summaries):
        state: AssessmentState = "COLD_SIGNAL_STRONG_AGREEMENT"
        cold_signal = "COLD_SIGNAL_DETECTED"
        agreement = "ALL_MODELS_BELOW_5C"
        uncertainty: UncertaintyLevel = "MODERATE" if spread_range < 3.0 else "ELEVATED"
        headline = f"Cold-weather signal: all 7 models forecast <= {EXPERIMENTAL_THRESHOLD_C:.1f} °C"
        uncertainty_note = (
            f"ECMWF minimum is {ecmwf_full_min:.1f} °C and 7-model ensemble median is "
            f"{ensemble_median_full_min:.1f} °C (model spread {spread_range:.1f} °C)."
        )
        next_step = (
            "Check official IMD Jaipur cold-wave/frost advisories and local KVK guidance; inspect "
            "exposed or low-lying mustard plots."
        )
        live_eligible = bool(is_validated_for_live_alerts and data_mode == "LIVE")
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
        cold_names = ", ".join(s.display_name for s in cold_models)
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

    return AssessmentResult(
        station_id=station.station_id,
        station_name=station.name,
        wmo_id=station.wmo_id,
        validation_status=validation_status,
        night_date=target_night_date.isoformat(),
        night_window_ist=window_label_ist,
        night_window_start_utc=start_utc.isoformat().replace("+00:00", "Z"),
        night_window_end_utc=end_utc.isoformat().replace("+00:00", "Z"),
        data_mode=data_mode,
        state=state,
        cold_signal=cold_signal,
        agreement=agreement,
        uncertainty_level=uncertainty,
        models_cross_threshold=cross_threshold,
        ecmwf_full_window_min_c=ecmwf_full_min,
        ensemble_median_full_window_min_c=ensemble_median_full_min,
        ecmwf_sampled_4hr_min_c=ecmwf_sampled_min,
        ensemble_median_sampled_4hr_min_c=ensemble_median_sampled_min,
        model_spread_range_c=spread_range,
        model_summaries=tuple(summaries),
        missing_or_stale_reasons=(),
        fetched_at_utc=fetched_iso,
        forecast_age_hours=age_hours,
        headline=headline,
        uncertainty_note=uncertainty_note,
        next_step=next_step,
        threshold_c=EXPERIMENTAL_THRESHOLD_C,
        disclosure=EXPERIMENTAL_DISCLOSURE,
        actionable_live_eligible=live_eligible,
    )
