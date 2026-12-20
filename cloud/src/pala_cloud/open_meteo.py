"""Open-Meteo HTTP retrieval for Pala V2 AWS Lambda handlers."""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone

from pala_cloud.config import FORECAST_MODELS, night_utc_bounds

FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"


def fetch_point_weather(
    *,
    latitude: float,
    longitude: float,
    target_night_date: date,
    timeout_s: int = 8,
) -> dict:
    """Fetch current temperature and tonight's ECMWF minimum for any coordinate."""
    params = urllib.parse.urlencode(
        {
            "latitude": f"{latitude:.4f}",
            "longitude": f"{longitude:.4f}",
            "current": "temperature_2m",
            "hourly": "temperature_2m",
            "models": "ecmwf_ifs025",
            "timezone": "UTC",
            "forecast_days": "2",
        }
    )
    req = urllib.request.Request(
        f"{FORECAST_API_URL}?{params}",
        headers={"User-Agent": "PalaV2-Cloud/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    current = payload.get("current") or {}
    cur_temp = current.get("temperature_2m")
    cur_val = round(float(cur_temp), 2) if isinstance(cur_temp, (int, float)) and math.isfinite(cur_temp) else None

    start_utc, end_utc = night_utc_bounds(target_night_date)
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or []
    night_vals: list[float] = []
    for raw_ts, raw_temp in zip(times, temps):
        if not isinstance(raw_temp, (int, float)) or not math.isfinite(raw_temp):
            continue
        ts_text = str(raw_ts).strip()
        if ts_text.endswith("Z"):
            ts_text = ts_text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(ts_text)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if start_utc <= dt.astimezone(timezone.utc) <= end_utc:
            night_vals.append(float(raw_temp))

    return {
        "current_temperature_c": cur_val,
        "current_observed_time_utc": str(current.get("time") or "") + "Z" if current.get("time") else None,
        "tonight_min_c": round(min(night_vals), 2) if night_vals else None,
        "fetched_at_utc": now_iso,
        "source": "Open-Meteo ECMWF IFS",
    }


def fetch_model_hourly(
    *,
    latitude: float,
    longitude: float,
    model_id: str,
    timeout_s: int = 8,
) -> list[dict]:
    """Fetch 2-day hourly temperature_2m for one Open-Meteo NWP model."""
    params = urllib.parse.urlencode(
        {
            "latitude": f"{latitude:.4f}",
            "longitude": f"{longitude:.4f}",
            "hourly": "temperature_2m",
            "models": model_id,
            "timezone": "UTC",
            "forecast_days": "2",
        }
    )
    req = urllib.request.Request(
        f"{FORECAST_API_URL}?{params}",
        headers={"User-Agent": "PalaV2-Cloud/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or []
    out: list[dict] = []
    for raw_ts, raw_temp in zip(times, temps):
        if raw_temp is None:
            continue
        ts_text = str(raw_ts).strip()
        if not ts_text.endswith("Z") and "+" not in ts_text:
            ts_text += ":00Z" if len(ts_text) == 16 else "Z"
        out.append(
            {
                "model_id": model_id,
                "valid_time_utc": ts_text,
                "temperature_c": float(raw_temp),
                "fetched_at_utc": now_iso,
            }
        )
    return out


def fetch_churu_seven_models(
    *,
    latitude: float,
    longitude: float,
) -> tuple[list[dict], list[dict[str, str]]]:
    points: list[dict] = []
    errors: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=len(FORECAST_MODELS)) as pool:
        futs = {
            pool.submit(
                fetch_model_hourly,
                latitude=latitude,
                longitude=longitude,
                model_id=m_id,
            ): m_id
            for m_id in FORECAST_MODELS
        }
        for fut in as_completed(futs):
            m_id = futs[fut]
            try:
                points.extend(fut.result())
            except Exception as exc:
                errors.append({"model_id": m_id, "error": str(exc)})
    return points, errors
