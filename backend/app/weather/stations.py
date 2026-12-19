"""Verified station metadata and deterministic NWP model registry for Phase 1B."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WeatherStation:
    station_id: str
    wmo_id: str
    ghcnh_id: str
    name: str
    state: str
    latitude: float
    longitude: float
    elevation_m: float
    timezone: str


@dataclass(frozen=True)
class ForecastModelSpec:
    model_id: str
    display_name: str
    provider: str
    init_cadence_note: str
    assumed_publication_delay_hours: float


CHURU_STATION = WeatherStation(
    station_id="churu_wmo_42170",
    wmo_id="42170",
    ghcnh_id="INM00042170",
    name="Churu",
    state="Rajasthan",
    latitude=28.2500,
    longitude=74.9167,
    elevation_m=291.0,
    timezone="Asia/Kolkata",
)

FORECAST_MODELS: tuple[ForecastModelSpec, ...] = (
    ForecastModelSpec(
        model_id="ecmwf_ifs025",
        display_name="ECMWF IFS",
        provider="ECMWF",
        init_cadence_note="00Z/12Z global deterministic runs; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=6.0,
    ),
    ForecastModelSpec(
        model_id="gfs_global",
        display_name="NOAA GFS",
        provider="NOAA/NCEP",
        init_cadence_note="00Z/06Z/12Z/18Z cycles; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=4.5,
    ),
    ForecastModelSpec(
        model_id="icon_global",
        display_name="DWD ICON",
        provider="DWD",
        init_cadence_note="00Z/12Z global cycles; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=4.5,
    ),
    ForecastModelSpec(
        model_id="jma_seamless",
        display_name="JMA",
        provider="JMA",
        init_cadence_note="Global seamless feed; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=5.0,
    ),
    ForecastModelSpec(
        model_id="gem_global",
        display_name="GEM",
        provider="ECCC",
        init_cadence_note="00Z/12Z global deterministic cycles; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=5.0,
    ),
    ForecastModelSpec(
        model_id="meteofrance_arpege_world",
        display_name="Météo-France ARPEGE",
        provider="Météo-France",
        init_cadence_note="00Z/12Z global cycles; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=5.0,
    ),
    ForecastModelSpec(
        model_id="ukmo_global_deterministic_10km",
        display_name="UKMO",
        provider="UK Met Office",
        init_cadence_note="00Z/12Z global deterministic runs; Open-Meteo archive exposes init time only, not verified publication time.",
        assumed_publication_delay_hours=5.0,
    ),
)

MODEL_MAP: dict[str, ForecastModelSpec] = {m.model_id: m for m in FORECAST_MODELS}
