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


@dataclass(frozen=True)
class PilotLocation:
    location_id: str
    name: str
    district: str
    latitude: float
    longitude: float
    validation_status: str  # "preliminary_temp_only" | "unvalidated"
    t06_status: str
    has_historical_demo: bool
    coverage_note: str


PILOT_LOCATIONS: tuple[PilotLocation, ...] = (
    PilotLocation(
        location_id=CHURU_STATION.station_id,
        name="Churu",
        district="Churu",
        latitude=CHURU_STATION.latitude,
        longitude=CHURU_STATION.longitude,
        validation_status="preliminary_temp_only",
        t06_status="BLOCKED",
        has_historical_demo=True,
        coverage_note=(
            "Co-located WMO 42170 / GHCNh INM00042170 station. Preliminary temperature validation "
            "complete (10 Dec Single Runs with assumed publication delays, 19 Jan Previous Runs); "
            "full T06 remains BLOCKED pending confirmed publication timestamps. Air temperature != field frost."
        ),
    ),
    PilotLocation(
        location_id="bharatpur_demo",
        name="Bharatpur",
        district="Bharatpur",
        latitude=27.2152,
        longitude=77.5030,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note=(
            "Demonstration location only. No 2026 archived WMO/GHCNh series available for Bharatpur; "
            "Churu validation results must not be assumed to apply here."
        ),
    ),
    PilotLocation(
        location_id="fatehpur_sikar_demo",
        name="Fatehpur (Sikar)",
        district="Sikar",
        latitude=27.9946,
        longitude=74.9561,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note=(
            "Demonstration location only. No public historical station archive for Fatehpur (Sikar); "
            "Churu validation results must not be assumed to apply here."
        ),
    ),
    PilotLocation(
        location_id="harsawa_bara_sikar_demo",
        name="Harsawa Bara (Sikar)",
        district="Sikar",
        latitude=27.9168,
        longitude=74.9851,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note=(
            "Demonstration location only. No public historical station archive for Harsawa Bara; "
            "Churu validation results must not be assumed to apply here."
        ),
    ),
    PilotLocation(
        location_id="jhunjhunu_demo",
        name="Jhunjhunu",
        district="Jhunjhunu",
        latitude=28.1256,
        longitude=75.3980,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note=(
            "Demonstration location only. Nearest archived WMO station is Pilani (~29.3 km away); "
            "local validation not yet executed."
        ),
    ),
    PilotLocation(
        location_id="nagaur_demo",
        name="Nagaur",
        district="Nagaur",
        latitude=27.2020,
        longitude=73.7339,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note=(
            "Demonstration location only. No local historical WMO/GHCNh archive inside Nagaur; "
            "Churu validation results must not be assumed to apply here."
        ),
    ),
)

PILOT_LOCATION_MAP: dict[str, PilotLocation] = {loc.location_id: loc for loc in PILOT_LOCATIONS}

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
