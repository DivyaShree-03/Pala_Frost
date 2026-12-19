"""T06 leakage-safe scientific forecast comparison and evaluation for Churu WMO 42170."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from app.weather.ingestion import (
    ForecastPoint,
    ObservationPoint,
    decision_cutoff_utc,
    expected_primary_observed_timestamps,
    is_in_primary_night_window,
)
from app.weather.stations import FORECAST_MODELS, MODEL_MAP, WeatherStation

EXPERIMENTAL_COLD_THRESHOLD_C = 5.0
THRESHOLD_DISCLOSURE = (
    "Experimental 5.0 C air-temperature evaluation proxy only; NOT a validated crop frost threshold."
)


@dataclass(frozen=True)
class NightComparisonRow:
    night_date: str  # YYYY-MM-DD (morning IST date D)
    station_id: str
    observed_sampled_min_c: float
    observed_hours_utc: tuple[str, ...]
    persistence_pred_c: float
    model_preds_c: dict[str, float]
    ensemble_median_c: float
    model_spread_range_c: float
    model_spread_stdev_c: float
    lead_hours_label: str


@dataclass(frozen=True)
class ExcludedNight:
    night_date: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class StrategyMetrics:
    strategy_id: str
    display_name: str
    n_valid_nights: int
    mae_c: float
    rmse_c: float
    bias_c: float
    max_abs_error_c: float
    obs_le_5c: int
    pred_le_5c: int
    cold_hits_le_5c: int
    cold_misses_le_5c: int
    cold_false_positives_le_5c: int


@dataclass(frozen=True)
class ValidationReport:
    regime: str
    regime_label: str
    station_id: str
    station_name: str
    wmo_id: str
    night_window_ist: str
    sampled_utc_hours_note: str
    experimental_threshold_c: float
    threshold_disclosure: str
    attempted_nights: int
    valid_nights: int
    excluded_nights: tuple[ExcludedNight, ...]
    rows: tuple[NightComparisonRow, ...]
    metrics: tuple[StrategyMetrics, ...]
    mean_model_spread_range_c: float
    max_model_spread_range_c: float
    mean_model_spread_stdev_c: float
    strongest_model_mae: str
    weakest_model_mae: str


def _parse_utc(iso_ts: str) -> datetime:
    t = iso_ts.strip()
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    dt = datetime.fromisoformat(t)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_complete_obs_night(
    night_date: date,
    obs_by_ts: dict[str, ObservationPoint],
) -> tuple[float | None, tuple[str, ...], list[str]]:
    expected_ts = expected_primary_observed_timestamps(night_date)
    temps: list[float] = []
    reasons: list[str] = []
    for ts in expected_ts:
        dt = _parse_utc(ts)
        if not is_in_primary_night_window(dt, night_date):
            reasons.append(f"timestamp_outside_window:{ts}")
            continue
        obs = obs_by_ts.get(ts)
        if obs is None or obs.temperature_c is None or not math.isfinite(obs.temperature_c):
            reasons.append(f"missing_obs:{ts}")
        else:
            temps.append(obs.temperature_c)
    if reasons:
        return None, expected_ts, reasons
    return min(temps), expected_ts, []


def _check_forecast_point_leakage(
    fp: ForecastPoint,
    night_date: date,
    regime: str,
) -> str | None:
    valid_dt = _parse_utc(fp.valid_time_utc)
    if not is_in_primary_night_window(valid_dt, night_date):
        return f"forecast_outside_window:{fp.model_id}:{fp.valid_time_utc}"
    if regime == "single_run":
        if not fp.init_time_utc or not fp.assumed_available_utc:
            return f"missing_init_metadata:{fp.model_id}:{fp.valid_time_utc}"
        init_dt = _parse_utc(fp.init_time_utc)
        avail_dt = _parse_utc(fp.assumed_available_utc)
        cutoff_dt = decision_cutoff_utc(night_date)
        if not (init_dt < valid_dt):
            return f"non_positive_lead:{fp.model_id}:{fp.valid_time_utc}"
        if avail_dt >= cutoff_dt:
            return f"after_decision_cutoff:{fp.model_id}:{fp.valid_time_utc}"
    return None


def _select_forecast_point(
    forecast_index: dict[tuple[str, str, str], ForecastPoint] | dict[tuple[str, str], ForecastPoint],
    model_id: str,
    ts: str,
    night_date: date,
    regime: str,
) -> ForecastPoint | None:
    if regime == "single_run":
        expected_init = (
            datetime(night_date.year, night_date.month, night_date.day, 0, 0, tzinfo=timezone.utc)
            - timedelta(days=1)
        ).isoformat().replace("+00:00", "Z")
        hit = forecast_index.get((model_id, expected_init, ts))  # type: ignore[arg-type]
        if hit is not None:
            return hit
    return forecast_index.get((model_id, ts))  # type: ignore[arg-type]


def evaluate_regime(
    *,
    station: WeatherStation,
    regime: str,
    regime_label: str,
    night_dates: Iterable[date],
    forecast_map: dict[tuple[str, str], ForecastPoint] | dict[tuple[str, str, str], ForecastPoint],
    obs_by_ts: dict[str, ObservationPoint],
    model_ids: tuple[str, ...] = tuple(m.model_id for m in FORECAST_MODELS),
) -> ValidationReport:
    """Evaluate all models, ensemble median, and persistence on identical matched nights."""
    sorted_dates = sorted(set(night_dates))
    valid_rows: list[NightComparisonRow] = []
    excluded: list[ExcludedNight] = []

    for d in sorted_dates:
        reasons: list[str] = []
        obs_min, expected_ts, obs_reasons = _extract_complete_obs_night(d, obs_by_ts)
        reasons.extend(obs_reasons)

        prior_min, _, prior_reasons = _extract_complete_obs_night(d - timedelta(days=1), obs_by_ts)
        if prior_reasons:
            reasons.append("missing_prior_night_for_persistence")

        per_model_hourly: dict[str, list[float]] = {}
        lead_hours_seen: list[float] = []
        for m_id in model_ids:
            series: list[float] = []
            for ts in expected_ts:
                fp = _select_forecast_point(forecast_map, m_id, ts, d, regime)
                if fp is None or not math.isfinite(fp.temperature_c):
                    reasons.append(f"missing_forecast:{m_id}:{ts}")
                    continue
                leak_err = _check_forecast_point_leakage(fp, d, regime)
                if leak_err is not None:
                    reasons.append(leak_err)
                    continue
                series.append(fp.temperature_c)
                if fp.lead_hours is not None:
                    lead_hours_seen.append(fp.lead_hours)
            if len(series) == len(expected_ts):
                per_model_hourly[m_id] = series

        if reasons or obs_min is None or prior_min is None or len(per_model_hourly) != len(model_ids):
            excluded.append(ExcludedNight(night_date=d.isoformat(), reasons=tuple(sorted(set(reasons)))))
            continue

        model_mins = {m_id: min(vals) for m_id, vals in per_model_hourly.items()}
        hourly_medians = [
            statistics.median(per_model_hourly[m_id][idx] for m_id in model_ids)
            for idx in range(len(expected_ts))
        ]
        ensemble_median = float(min(hourly_medians))
        min_values = list(model_mins.values())
        spread_range = float(max(min_values) - min(min_values))
        spread_stdev = float(statistics.stdev(min_values)) if len(min_values) >= 2 else 0.0

        if regime == "single_run" and lead_hours_seen:
            lead_label = f"{min(lead_hours_seen):.1f}-{max(lead_hours_seen):.1f}h from 00:00 UTC init"
        else:
            lead_label = "fixed-lead previous_day1 (24h prior benchmark)"

        valid_rows.append(
            NightComparisonRow(
                night_date=d.isoformat(),
                station_id=station.station_id,
                observed_sampled_min_c=obs_min,
                observed_hours_utc=expected_ts,
                persistence_pred_c=prior_min,
                model_preds_c=model_mins,
                ensemble_median_c=ensemble_median,
                model_spread_range_c=spread_range,
                model_spread_stdev_c=spread_stdev,
                lead_hours_label=lead_label,
            )
        )

    strategies: list[tuple[str, str, list[float]]] = []
    for m_id in model_ids:
        strategies.append((m_id, MODEL_MAP[m_id].display_name, [r.model_preds_c[m_id] for r in valid_rows]))
    strategies.append(("ensemble_median", "Ensemble Median (7 models)", [r.ensemble_median_c for r in valid_rows]))
    strategies.append(("persistence", "Persistence (prior night)", [r.persistence_pred_c for r in valid_rows]))

    obs_series = [r.observed_sampled_min_c for r in valid_rows]
    metrics_list: list[StrategyMetrics] = []
    for strat_id, disp, preds in strategies:
        n = len(obs_series)
        if n == 0:
            metrics_list.append(
                StrategyMetrics(
                    strategy_id=strat_id,
                    display_name=disp,
                    n_valid_nights=0,
                    mae_c=math.nan,
                    rmse_c=math.nan,
                    bias_c=math.nan,
                    max_abs_error_c=math.nan,
                    obs_le_5c=0,
                    pred_le_5c=0,
                    cold_hits_le_5c=0,
                    cold_misses_le_5c=0,
                    cold_false_positives_le_5c=0,
                )
            )
            continue
        errors = [p - o for p, o in zip(preds, obs_series)]
        abs_errors = [abs(e) for e in errors]
        mae = sum(abs_errors) / n
        rmse = math.sqrt(sum(e * e for e in errors) / n)
        bias = sum(errors) / n
        obs_cold = [o <= EXPERIMENTAL_COLD_THRESHOLD_C for o in obs_series]
        pred_cold = [p <= EXPERIMENTAL_COLD_THRESHOLD_C for p in preds]
        hits = sum(oc and pc for oc, pc in zip(obs_cold, pred_cold))
        misses = sum(oc and not pc for oc, pc in zip(obs_cold, pred_cold))
        fps = sum((not oc) and pc for oc, pc in zip(obs_cold, pred_cold))
        metrics_list.append(
            StrategyMetrics(
                strategy_id=strat_id,
                display_name=disp,
                n_valid_nights=n,
                mae_c=round(mae, 3),
                rmse_c=round(rmse, 3),
                bias_c=round(bias, 3),
                max_abs_error_c=round(max(abs_errors), 3),
                obs_le_5c=sum(obs_cold),
                pred_le_5c=sum(pred_cold),
                cold_hits_le_5c=hits,
                cold_misses_le_5c=misses,
                cold_false_positives_le_5c=fps,
            )
        )

    individual_metrics = [m for m in metrics_list if m.strategy_id in model_ids and m.n_valid_nights > 0]
    if individual_metrics:
        strongest = min(individual_metrics, key=lambda m: (m.mae_c, m.rmse_c, m.strategy_id)).display_name
        weakest = max(individual_metrics, key=lambda m: (m.mae_c, m.rmse_c, m.strategy_id)).display_name
    else:
        strongest = "N/A (no valid nights)"
        weakest = "N/A (no valid nights)"

    mean_range = round(sum(r.model_spread_range_c for r in valid_rows) / len(valid_rows), 3) if valid_rows else 0.0
    max_range = round(max((r.model_spread_range_c for r in valid_rows), default=0.0), 3)
    mean_std = round(sum(r.model_spread_stdev_c for r in valid_rows) / len(valid_rows), 3) if valid_rows else 0.0

    return ValidationReport(
        regime=regime,
        regime_label=regime_label,
        station_id=station.station_id,
        station_name=station.name,
        wmo_id=station.wmo_id,
        night_window_ist="18:00-08:00 IST (12:30 UTC D-1 to 02:30 UTC D)",
        sampled_utc_hours_note="4 identical synoptic hours: 15:00Z, 18:00Z, 21:00Z (D-1) and 00:00Z (D). 03:00Z (08:30 IST) excluded.",
        experimental_threshold_c=EXPERIMENTAL_COLD_THRESHOLD_C,
        threshold_disclosure=THRESHOLD_DISCLOSURE,
        attempted_nights=len(sorted_dates),
        valid_nights=len(valid_rows),
        excluded_nights=tuple(excluded),
        rows=tuple(valid_rows),
        metrics=tuple(metrics_list),
        mean_model_spread_range_c=mean_range,
        max_model_spread_range_c=max_range,
        mean_model_spread_stdev_c=mean_std,
        strongest_model_mae=strongest,
        weakest_model_mae=weakest,
    )
