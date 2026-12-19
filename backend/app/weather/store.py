"""SQLite provenance store for ingested forecasts and station observations."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from app.weather.ingestion import ForecastPoint, ObservationPoint


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS forecast_points (
    station_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    regime TEXT NOT NULL,
    init_key TEXT NOT NULL,
    valid_time_utc TEXT NOT NULL,
    temperature_c REAL NOT NULL,
    init_time_utc TEXT,
    assumed_available_utc TEXT,
    lead_hours REAL,
    fetched_at_utc TEXT NOT NULL,
    source_url TEXT NOT NULL,
    grid_lat REAL NOT NULL,
    grid_lon REAL NOT NULL,
    grid_elevation_m REAL NOT NULL,
    PRIMARY KEY (station_id, model_id, regime, init_key, valid_time_utc)
);

CREATE TABLE IF NOT EXISTS observation_points (
    station_id TEXT NOT NULL,
    source TEXT NOT NULL,
    observed_at_utc TEXT NOT NULL,
    temperature_c REAL,
    reported_tmin_c REAL,
    tmin_period_note TEXT,
    quality_code TEXT NOT NULL,
    report_type TEXT NOT NULL,
    station_lat REAL,
    station_lon REAL,
    fetched_at_utc TEXT NOT NULL,
    source_url TEXT NOT NULL,
    PRIMARY KEY (station_id, source, observed_at_utc)
);
"""


def init_weather_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


def save_forecast_points(db_path: Path, points: list[ForecastPoint]) -> int:
    init_weather_db(db_path)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO forecast_points (
                station_id, model_id, regime, init_key, valid_time_utc, temperature_c,
                init_time_utc, assumed_available_utc, lead_hours, fetched_at_utc,
                source_url, grid_lat, grid_lon, grid_elevation_m
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    p.station_id, p.model_id, p.regime, p.init_time_utc or "", p.valid_time_utc,
                    p.temperature_c, p.init_time_utc, p.assumed_available_utc, p.lead_hours,
                    p.fetched_at_utc, p.source_url, p.grid_lat, p.grid_lon, p.grid_elevation_m,
                )
                for p in points
            ],
        )
        conn.commit()
    return len(points)


def save_observation_points(db_path: Path, points: list[ObservationPoint]) -> int:
    init_weather_db(db_path)
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO observation_points (
                station_id, source, observed_at_utc, temperature_c, reported_tmin_c,
                tmin_period_note, quality_code, report_type, station_lat, station_lon,
                fetched_at_utc, source_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    p.station_id, p.source, p.observed_at_utc, p.temperature_c, p.reported_tmin_c,
                    p.tmin_period_note, p.quality_code, p.report_type, p.station_lat, p.station_lon,
                    p.fetched_at_utc, p.source_url,
                )
                for p in points
            ],
        )
        conn.commit()
    return len(points)


def load_forecast_points(
    db_path: Path,
    station_id: str,
    regime: str,
) -> list[ForecastPoint]:
    """Return all persisted ForecastPoints for `(station_id, regime)`."""
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        rows = conn.execute(
            """
            SELECT station_id, model_id, regime, valid_time_utc, temperature_c,
                   init_time_utc, assumed_available_utc, lead_hours, fetched_at_utc,
                   source_url, grid_lat, grid_lon, grid_elevation_m
            FROM forecast_points
            WHERE station_id = ? AND regime = ?
            ORDER BY model_id, init_key, valid_time_utc
            """,
            (station_id, regime),
        ).fetchall()
    return [ForecastPoint(*r) for r in rows]


def load_forecast_map(
    db_path: Path,
    station_id: str,
    regime: str,
) -> dict[tuple[str, str], ForecastPoint]:
    """Return {(model_id, valid_time_utc): ForecastPoint}."""
    return {(p.model_id, p.valid_time_utc): p for p in load_forecast_points(db_path, station_id, regime)}


def load_observation_map(
    db_path: Path,
    station_id: str,
    source: str,
) -> dict[str, ObservationPoint]:
    """Return {observed_at_utc: ObservationPoint}."""
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        rows = conn.execute(
            """
            SELECT station_id, source, observed_at_utc, temperature_c, reported_tmin_c,
                   tmin_period_note, quality_code, report_type, station_lat, station_lon,
                   fetched_at_utc, source_url
            FROM observation_points
            WHERE station_id = ? AND source = ?
            ORDER BY observed_at_utc
            """,
            (station_id, source),
        ).fetchall()
    return {r[2]: ObservationPoint(*r) for r in rows}
