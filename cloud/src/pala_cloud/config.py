"""Shared station, model, GPS rule, and time-window constants matching Pala V2 local safety rules."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
EXPERIMENTAL_THRESHOLD_C = 5.0
CHURU_MAX_EFFECTIVE_KM = 10.0
CHURU_MAX_ACCURACY_M = 1000.0
MAX_LIVE_FORECAST_AGE_HOURS = 12.0

PRIMARY_OBSERVED_UTC_OFFSETS: tuple[tuple[int, int], ...] = (
    (-1, 15),  # 15:00 UTC (D-1) = 20:30 IST
    (-1, 18),  # 18:00 UTC (D-1) = 23:30 IST
    (-1, 21),  # 21:00 UTC (D-1) = 02:30 IST
    (0, 0),    # 00:00 UTC (D)   = 05:30 IST
)


@dataclass(frozen=True)
class PilotLocation:
    location_id: str
    name: str
    district: str
    latitude: float
    longitude: float
    validation_status: str
    t06_status: str
    has_historical_demo: bool
    coverage_note: str


CHURU_STATION = PilotLocation(
    location_id="churu_wmo_42170",
    name="Churu",
    district="Churu",
    latitude=28.2500,
    longitude=74.9167,
    validation_status="preliminary_temp_only",
    t06_status="BLOCKED",
    has_historical_demo=True,
    coverage_note=(
        "Co-located WMO 42170 / GHCNh INM00042170 station. Preliminary temperature validation "
        "complete; full T06 remains BLOCKED pending verified publication timestamps."
    ),
)

PILOT_LOCATIONS: tuple[PilotLocation, ...] = (
    CHURU_STATION,
    PilotLocation(
        location_id="bharatpur_demo",
        name="Bharatpur",
        district="Bharatpur",
        latitude=27.2152,
        longitude=77.5030,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note="Demonstration location only; Churu validation does not apply.",
    ),
    PilotLocation(
        location_id="fatehpur_sikar_demo",
        name="Fatehpur",
        district="Sikar",
        latitude=27.9946,
        longitude=74.9561,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note="Demonstration location only; Churu validation does not apply.",
    ),
    PilotLocation(
        location_id="harsawa_bara_sikar_demo",
        name="Harsawa Bara",
        district="Sikar",
        latitude=27.9168,
        longitude=74.9851,
        validation_status="unvalidated",
        t06_status="BLOCKED",
        has_historical_demo=False,
        coverage_note="Demonstration location only; Churu validation does not apply.",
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
        coverage_note="Demonstration location only; local validation not yet executed.",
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
        coverage_note="Demonstration location only; Churu validation does not apply.",
    ),
)

PILOT_LOCATION_MAP = {loc.location_id: loc for loc in PILOT_LOCATIONS}

FORECAST_MODELS: tuple[str, ...] = (
    "ecmwf_ifs025",
    "gfs_global",
    "icon_global",
    "jma_seamless",
    "gem_global",
    "meteofrance_arpege_world",
    "ukmo_global_deterministic_10km",
)

MODEL_DISPLAY_NAMES: dict[str, str] = {
    "ecmwf_ifs025": "ECMWF IFS",
    "gfs_global": "NOAA GFS",
    "icon_global": "DWD ICON",
    "jma_seamless": "JMA",
    "gem_global": "GEM",
    "meteofrance_arpege_world": "Météo-France ARPEGE",
    "ukmo_global_deterministic_10km": "UKMO",
}


def current_ist_night_date(now_utc: datetime | None = None) -> date:
    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    if now_ist.hour >= 8:
        return (now_ist + timedelta(days=1)).date()
    return now_ist.date()


def night_utc_bounds(target_night_date: date) -> tuple[datetime, datetime]:
    prev_day = target_night_date - timedelta(days=1)
    start_ist = datetime.combine(prev_day, time(18, 0), tzinfo=IST)
    end_ist = datetime.combine(target_night_date, time(8, 0), tzinfo=IST)
    return start_ist.astimezone(timezone.utc), end_ist.astimezone(timezone.utc)


def is_in_primary_night_window(ts_utc: datetime, target_night_date: date) -> bool:
    start_utc, end_utc = night_utc_bounds(target_night_date)
    ts_norm = ts_utc.astimezone(timezone.utc)
    if ts_norm < start_utc or ts_norm > end_utc:
        return False
    if ts_norm.hour == 3 and ts_norm.minute == 0:
        return False
    return True


def expected_primary_observed_timestamps(target_night_date: date) -> tuple[str, ...]:
    out: list[str] = []
    for day_offset, hour_utc in PRIMARY_OBSERVED_UTC_OFFSETS:
        d = target_night_date + timedelta(days=day_offset)
        dt = datetime(d.year, d.month, d.day, hour_utc, 0, tzinfo=timezone.utc)
        out.append(dt.isoformat().replace("+00:00", "Z"))
    return tuple(out)


def night_window_label(night_date: date) -> str:
    prev_day = night_date - timedelta(days=1)
    return f"{prev_day.isoformat()} 18:00 IST – {night_date.isoformat()} 08:00 IST"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_km = 6371.0088
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * (math.sin(dl / 2) ** 2)
    return 2.0 * r_km * math.asin(min(1.0, math.sqrt(a)))


def evaluate_gps_location(
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
) -> dict:
    if (
        latitude is None
        or longitude is None
        or accuracy_m is None
        or not (math.isfinite(latitude) and math.isfinite(longitude) and math.isfinite(accuracy_m))
        or not (-90.0 <= latitude <= 90.0)
        or not (-180.0 <= longitude <= 180.0)
        or accuracy_m < 0.0
    ):
        return {
            "status": "INVALID_COORDINATES",
            "suggested_location_id": None,
            "requires_confirmation": False,
            "auto_assigned": False,
            "distance_km": None,
            "accuracy_m": accuracy_m,
            "effective_distance_km": None,
            "message_en": "GPS reading was invalid or incomplete. Please select your area manually.",
            "message_hi": "GPS स्थान सही नहीं मिला। कृपया सूची से अपना क्षेत्र चुनें।",
        }

    dist_km = round(
        haversine_km(latitude, longitude, CHURU_STATION.latitude, CHURU_STATION.longitude),
        2,
    )
    eff_km = round(dist_km + (accuracy_m / 1000.0), 2)

    if accuracy_m > CHURU_MAX_ACCURACY_M:
        return {
            "status": "POOR_ACCURACY",
            "suggested_location_id": None,
            "requires_confirmation": False,
            "auto_assigned": False,
            "distance_km": dist_km,
            "accuracy_m": round(accuracy_m, 1),
            "effective_distance_km": eff_km,
            "message_en": "GPS accuracy is wider than 1 km. Please select your area manually.",
            "message_hi": "GPS की सटीकता 1 किमी से कम है। कृपया सूची से अपना क्षेत्र चुनें।",
        }

    if eff_km <= CHURU_MAX_EFFECTIVE_KM:
        return {
            "status": "SUGGEST_CHURU",
            "suggested_location_id": CHURU_STATION.location_id,
            "requires_confirmation": True,
            "auto_assigned": False,
            "distance_km": dist_km,
            "accuracy_m": round(accuracy_m, 1),
            "effective_distance_km": eff_km,
            "message_en": f"Your GPS is within ~{eff_km:.1f} km of Churu station. Confirm Churu?",
            "message_hi": f"आपका स्थान चूरू केंद्र से ~{eff_km:.1f} किमी के भीतर है। क्या चूरू चुनें?",
        }

    return {
        "status": "UNSUPPORTED_AREA",
        "suggested_location_id": None,
        "requires_confirmation": False,
        "auto_assigned": False,
        "distance_km": dist_km,
        "accuracy_m": round(accuracy_m, 1),
        "effective_distance_km": eff_km,
        "message_en": "Outside validated Churu station coverage.",
        "message_hi": "यह स्थान चूरू केंद्र के मान्य दायरे से बाहर है।",
    }
