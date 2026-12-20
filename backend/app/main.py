"""Pala V2 FastAPI backend: Phase 0-3 local API (T02, T03, T04, T05, T06, T08)."""
from __future__ import annotations

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.weather.alerts import (
    AlertFilterMode,
    create_test_fixture_alert,
    list_alerts,
    mark_alert_read,
    record_alert_from_assessment,
)
from app.weather.assessment import assess_night_forecast
from app.weather.ingestion import (
    IST_OFFSET,
    ForecastPoint,
    WeatherIngestionError,
    expected_primary_observed_timestamps,
    fetch_open_meteo_live_forecast,
    fetch_open_meteo_point_weather,
    night_utc_bounds,
)
from app.weather.location import evaluate_gps_location
from app.weather.market import get_mustard_market_info, is_api_key_configured
from app.weather.stations import CHURU_STATION, FORECAST_MODELS, PILOT_LOCATION_MAP, PILOT_LOCATIONS
from app.weather.store import (
    init_weather_db,
    load_forecast_points,
    load_observation_map,
    save_forecast_points,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = ROOT_DIR / "backend" / "data" / "pala.sqlite3"
DEFAULT_PHASE1B_DB_PATH = ROOT_DIR / "evidence" / "phase1b_churu.sqlite3"
DEFAULT_PHASE1B_REPORT_PATH = ROOT_DIR / "evidence" / "t06_validation_report.json"
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost",
    "capacitor://localhost",
]
LIVE_CACHE_MINUTES = 15


class ReadToggleBody(BaseModel):
    is_read: bool = True


class GpsCheckBody(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None


def get_db_path() -> Path:
    raw = os.getenv("PALA_DB_PATH", "").strip()
    if not raw:
        return DEFAULT_DB_PATH
    p = Path(raw)
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def get_phase1b_db_path() -> Path:
    raw = os.getenv("PALA_PHASE1B_DB_PATH", "").strip()
    if not raw:
        return DEFAULT_PHASE1B_DB_PATH
    p = Path(raw)
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def get_phase1b_report_path() -> Path:
    raw = os.getenv("PALA_PHASE1B_REPORT_PATH", "").strip()
    if not raw:
        return DEFAULT_PHASE1B_REPORT_PATH
    p = Path(raw)
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def get_cors_origins() -> list[str]:
    raw = os.getenv("PALA_CORS_ORIGINS", "").strip()
    if not raw:
        return DEFAULT_CORS_ORIGINS
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def check_sqlite(db_path: Path) -> tuple[bool, str | None]:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db_path, timeout=2.0)) as conn:
            row = conn.execute("SELECT 1").fetchone()
        return (row == (1,), None if row == (1,) else "Unexpected SQLite probe result")
    except sqlite3.Error as exc:
        return (False, str(exc))
    except OSError as exc:
        return (False, str(exc))


def current_ist_night_date(now_utc: datetime | None = None) -> date:
    """Return morning IST date D for tonight's 18:00-08:00 IST window."""
    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(timezone(IST_OFFSET))
    if now_ist.hour < 8:
        return now_ist.date()
    return now_ist.date() + timedelta(days=1)


def _fresh_cached_live_points(db_path: Path, now_utc: datetime) -> list[ForecastPoint] | None:
    if not db_path.is_file():
        return None
    init_weather_db(db_path)
    pts = load_forecast_points(db_path, CHURU_STATION.station_id, "live_forecast")
    if not pts:
        return None
    cutoff = now_utc - timedelta(minutes=LIVE_CACHE_MINUTES)
    fresh: list[ForecastPoint] = []
    for p in pts:
        try:
            f_dt = datetime.fromisoformat(p.fetched_at_utc.replace("Z", "+00:00"))
        except ValueError:
            continue
        if f_dt >= cutoff:
            fresh.append(p)
    if len({p.model_id for p in fresh}) < len(FORECAST_MODELS):
        return None
    return fresh


def create_app() -> FastAPI:
    app = FastAPI(
        title="Pala V2 Local API",
        version="0.3.0-phase3",
        description="Local-only Pala V2 API (Phase 3). No AWS or Telegram dependency.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> JSONResponse:
        db_path = get_db_path()
        db_ok, db_error = check_sqlite(db_path)
        payload = {
            "status": "ok" if db_ok else "degraded",
            "service": "pala-v2-backend",
            "phase": "phase-3",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "database": {
                "engine": "sqlite",
                "ok": db_ok,
                "error": db_error,
            },
            "market_api_key_configured": is_api_key_configured(),
            "cloud": "empty",
        }
        return JSONResponse(content=payload, status_code=200 if db_ok else 503)

    @app.get("/api/locations")
    def get_locations() -> dict:
        return {
            "locations": [asdict(loc) for loc in PILOT_LOCATIONS],
            "gps_mapping_rule": {
                "max_effective_radius_km": 10.0,
                "max_accuracy_m": 1000.0,
                "requires_confirmation": True,
                "auto_assign": False,
            },
        }

    @app.post("/api/locations/check-gps")
    def post_check_gps(body: GpsCheckBody) -> dict:
        result = evaluate_gps_location(
            latitude=body.latitude,
            longitude=body.longitude,
            accuracy_m=body.accuracy_m,
        )
        return asdict(result)

    @app.get("/api/assessment/churu/live")
    def get_churu_live_assessment(refresh: bool = Query(default=False)) -> dict:
        now_utc = datetime.now(timezone.utc)
        target_date = current_ist_night_date(now_utc)
        db_path = get_db_path()

        fetched_points: list[ForecastPoint] = []
        fetch_errors: list[dict[str, str]] = []
        used_cache = False

        if not refresh:
            cached = _fresh_cached_live_points(db_path, now_utc)
            if cached is not None:
                fetched_points = cached
                used_cache = True

        if not used_cache:
            with ThreadPoolExecutor(max_workers=len(FORECAST_MODELS)) as pool:
                future_map = {
                    pool.submit(
                        fetch_open_meteo_live_forecast,
                        CHURU_STATION,
                        model.model_id,
                        2,
                    ): model.model_id
                    for model in FORECAST_MODELS
                }
                for fut in as_completed(future_map):
                    m_id = future_map[fut]
                    try:
                        fetched_points.extend(fut.result())
                    except WeatherIngestionError as exc:
                        fetch_errors.append({"model_id": m_id, "error": str(exc)})
                    except Exception as exc:
                        fetch_errors.append({"model_id": m_id, "error": str(exc)})

            if fetched_points:
                save_forecast_points(db_path, fetched_points)

        current_weather: dict[str, object] | None = None
        try:
            current_weather = fetch_open_meteo_point_weather(
                latitude=CHURU_STATION.latitude,
                longitude=CHURU_STATION.longitude,
                target_night_date=target_date,
            )
        except WeatherIngestionError:
            current_weather = None

        assessment = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=target_date,
            forecast_points=fetched_points,
            data_mode="LIVE",
            reference_now_utc=now_utc,
            is_validated_for_live_alerts=False,
        )
        alert_outcome = record_alert_from_assessment(
            db_path,
            assessment,
            source_reference="Open-Meteo live forecast (T06 BLOCKED; experimental screening only)",
        )
        return {
            "assessment": asdict(assessment),
            "current_temperature_c": current_weather["current_temperature_c"] if current_weather else None,
            "current_observed_time_utc": current_weather["current_observed_time_utc"] if current_weather else None,
            "fetch_errors": fetch_errors,
            "used_cache": used_cache,
            "alert_outcome": asdict(alert_outcome),
        }

    @app.get("/api/weather/pilot/{location_id}/live")
    def get_pilot_live_weather(location_id: str) -> dict:
        loc = PILOT_LOCATION_MAP.get(location_id)
        if loc is None:
            raise HTTPException(status_code=404, detail="Unknown pilot location")
        now_utc = datetime.now(timezone.utc)
        target_date = current_ist_night_date(now_utc)
        try:
            weather = fetch_open_meteo_point_weather(
                latitude=loc.latitude,
                longitude=loc.longitude,
                target_night_date=target_date,
            )
        except WeatherIngestionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {
            "location_id": loc.location_id,
            "location_name": loc.name,
            "district": loc.district,
            "night_date": target_date.isoformat(),
            "assessment_available": loc.location_id == CHURU_STATION.station_id,
            **weather,
        }

    @app.post("/api/weather/gps-weather")
    def post_gps_weather(body: GpsCheckBody) -> dict:
        """Evaluate Churu GPS mapping and fetch ephemeral local weather without storing GPS coords."""
        gps_result = evaluate_gps_location(
            latitude=body.latitude,
            longitude=body.longitude,
            accuracy_m=body.accuracy_m,
        )
        weather: dict[str, object] | None = None
        weather_error: str | None = None
        area_label = "Your GPS location"
        if (
            gps_result.status in ("SUGGEST_CHURU", "UNSUPPORTED_AREA")
            and body.latitude is not None
            and body.longitude is not None
        ):
            if gps_result.status == "SUGGEST_CHURU":
                area_label = "Near Churu, Rajasthan"
            else:
                area_label = f"Area near {body.latitude:.1f}°N, {body.longitude:.1f}°E"
            try:
                target_date = current_ist_night_date()
                weather = fetch_open_meteo_point_weather(
                    latitude=body.latitude,
                    longitude=body.longitude,
                    target_night_date=target_date,
                )
            except WeatherIngestionError as exc:
                weather_error = str(exc)
        return {
            "gps": asdict(gps_result),
            "area_label": area_label,
            "assessment_available": False,
            "weather": weather,
            "weather_error": weather_error,
        }

    @app.get("/api/assessment/churu/historical-demo")
    def get_churu_historical_demo() -> dict:
        phase1b_db = get_phase1b_db_path()
        if not phase1b_db.is_file():
            raise HTTPException(
                status_code=404,
                detail="Phase 1B historical database not available locally. Run tools/run_phase1b_validation.py.",
            )
        target_date = date(2026, 1, 12)
        fc_points = load_forecast_points(phase1b_db, CHURU_STATION.station_id, "previous_runs_day1")
        obs_ghcnh = load_observation_map(phase1b_db, CHURU_STATION.station_id, "noaa_ghcnh")
        obs_ogimet = load_observation_map(phase1b_db, CHURU_STATION.station_id, "ogimet_synop")

        assessment = assess_night_forecast(
            station=CHURU_STATION,
            validation_status="preliminary_temp_only",
            target_night_date=target_date,
            forecast_points=fc_points,
            data_mode="REPLAY",
            is_validated_for_live_alerts=False,
        )
        db_path = get_db_path()
        alert_outcome = record_alert_from_assessment(
            db_path,
            assessment,
            source_reference="Phase 1B Churu WMO 42170 (2026-01-12) previous_runs_day1 + NOAA GHCNh",
        )
        sampled_hours = expected_primary_observed_timestamps(target_date)
        ghcnh_vals = {
            ts: obs_ghcnh[ts].temperature_c
            for ts in sampled_hours
            if ts in obs_ghcnh
        }
        ogimet_03z = obs_ogimet.get("2026-01-12T03:00:00Z")
        return {
            "assessment": asdict(assessment),
            "observed_evidence": {
                "station_id": CHURU_STATION.station_id,
                "wmo_id": CHURU_STATION.wmo_id,
                "ghcnh_4hr_utc": ghcnh_vals,
                "ghcnh_sampled_min_c": min(
                    (v for v in ghcnh_vals.values() if v is not None), default=None
                ),
                "ogimet_03z_tmin_c": ogimet_03z.reported_tmin_c if ogimet_03z else None,
                "ogimet_03z_note": ogimet_03z.tmin_period_note if ogimet_03z else None,
            },
            "alert_outcome": asdict(alert_outcome),
        }

    @app.get("/api/insights/churu")
    def get_churu_insights() -> dict:
        report_path = get_phase1b_report_path()
        if not report_path.is_file():
            return {
                "available": False,
                "t06_status": "BLOCKED",
                "qualification": (
                    "Phase 1B validation report not generated locally. Run tools/run_phase1b_validation.py."
                ),
                "report": None,
            }
        data = json.loads(report_path.read_text(encoding="utf-8"))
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

    @app.get("/api/market/mustard")
    @app.get("/api/market/prices")
    def get_market_mustard(
        district: str | None = Query(default=None),
        refresh: bool = Query(default=False),
    ) -> dict:
        return asdict(get_mustard_market_info(district=district, refresh=refresh))

    @app.get("/api/alerts")
    def get_alerts(mode: AlertFilterMode = Query(default="ALL")) -> dict:
        alerts = list_alerts(get_db_path(), mode=mode)
        return {
            "mode_filter": mode,
            "count": len(alerts),
            "alerts": [asdict(a) for a in alerts],
        }

    @app.post("/api/alerts/test-fixture")
    def post_test_fixture_alert() -> dict:
        target_date = current_ist_night_date()
        start_utc, end_utc = night_utc_bounds(target_date)
        prev_day = target_date - timedelta(days=1)
        outcome = create_test_fixture_alert(
            get_db_path(),
            location_id=CHURU_STATION.station_id,
            location_name=CHURU_STATION.name,
            night_date=target_date.isoformat(),
            night_window_ist=f"{prev_day.isoformat()} 18:00 IST – {target_date.isoformat()} 08:00 IST",
            night_window_start_utc=start_utc.isoformat().replace("+00:00", "Z"),
            night_window_end_utc=end_utc.isoformat().replace("+00:00", "Z"),
        )
        return asdict(outcome)

    @app.patch("/api/alerts/{alert_id}/read")
    def patch_alert_read(alert_id: str, body: ReadToggleBody) -> dict:
        updated = mark_alert_read(get_db_path(), alert_id=alert_id, is_read=body.is_read)
        if updated is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"alert": asdict(updated)}

    return app


app = create_app()
