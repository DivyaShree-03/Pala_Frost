"""T02 GPS-to-station prototype mapping rules with strict confirmation and uncertainty bounds."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from app.weather.stations import CHURU_STATION

MAX_HORIZONTAL_ACCURACY_M = 1000.0
MAX_EFFECTIVE_RADIUS_KM = 10.0

GpsMappingStatus = Literal[
    "SUGGEST_CHURU",
    "POOR_ACCURACY",
    "UNSUPPORTED_AREA",
    "INVALID_COORDINATES",
]

MAPPING_DISCLOSURE = (
    "Demonstration mapping rule only (station distance + horizontal accuracy <= 10 km, "
    "accuracy <= 1 km); not validated farm-level forecast coverage."
)


@dataclass(frozen=True)
class GpsCheckResult:
    status: GpsMappingStatus
    suggested_location_id: str | None
    suggested_location_name: str | None
    requires_confirmation: bool
    auto_assigned: bool
    distance_km: float | None
    accuracy_m: float | None
    effective_distance_km: float | None
    message_en: str
    message_hi: str
    disclosure: str


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_r_km = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * earth_r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def evaluate_gps_location(
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
) -> GpsCheckResult:
    """Evaluate GPS coordinates under the approved Churu 10 km / 1 km accuracy rule.

    Never silently assigns a location; always requires explicit user confirmation when suggested,
    and falls back to manual selection on invalid coordinates, poor accuracy, or unsupported area.
    """
    if (
        latitude is None
        or longitude is None
        or accuracy_m is None
        or isinstance(latitude, bool)
        or isinstance(longitude, bool)
        or isinstance(accuracy_m, bool)
        or not (math.isfinite(latitude) and math.isfinite(longitude) and math.isfinite(accuracy_m))
        or latitude < -90.0
        or latitude > 90.0
        or longitude < -180.0
        or longitude > 180.0
        or accuracy_m < 0.0
    ):
        return GpsCheckResult(
            status="INVALID_COORDINATES",
            suggested_location_id=None,
            suggested_location_name=None,
            requires_confirmation=False,
            auto_assigned=False,
            distance_km=None,
            accuracy_m=None,
            effective_distance_km=None,
            message_en="GPS coordinates or accuracy were missing or invalid. Please select your area manually.",
            message_hi="GPS स्थान या सटीकता उपलब्ध नहीं है। कृपया अपना क्षेत्र चुनें।",
            disclosure=MAPPING_DISCLOSURE,
        )

    dist_km = haversine_km(latitude, longitude, CHURU_STATION.latitude, CHURU_STATION.longitude)
    acc_km = accuracy_m / 1000.0
    effective_km = dist_km + acc_km

    if accuracy_m > MAX_HORIZONTAL_ACCURACY_M:
        return GpsCheckResult(
            status="POOR_ACCURACY",
            suggested_location_id=None,
            suggested_location_name=None,
            requires_confirmation=False,
            auto_assigned=False,
            distance_km=round(dist_km, 3),
            accuracy_m=round(accuracy_m, 1),
            effective_distance_km=round(effective_km, 3),
            message_en=(
                f"GPS accuracy ({accuracy_m:.0f} m) is worse than the 1,000 m limit. "
                "Please select your area manually."
            ),
            message_hi=(
                f"GPS सटीकता ({accuracy_m:.0f} मीटर) 1,000 मीटर सीमा से अधिक है। "
                "कृपया अपना क्षेत्र चुनें।"
            ),
            disclosure=MAPPING_DISCLOSURE,
        )

    if effective_km <= MAX_EFFECTIVE_RADIUS_KM:
        return GpsCheckResult(
            status="SUGGEST_CHURU",
            suggested_location_id=CHURU_STATION.station_id,
            suggested_location_name="Churu",
            requires_confirmation=True,
            auto_assigned=False,
            distance_km=round(dist_km, 3),
            accuracy_m=round(accuracy_m, 1),
            effective_distance_km=round(effective_km, 3),
            message_en=(
                f"You appear to be within {effective_km:.1f} km (distance + accuracy) of Churu station. "
                "Please confirm if you want to select Churu."
            ),
            message_hi=(
                f"आप चूरू केंद्र से {effective_km:.1f} किमी (दूरी + सटीकता) के भीतर हैं। "
                "कृपया पुष्टि करें कि क्या आप चूरू चुनना चाहते हैं।"
            ),
            disclosure=MAPPING_DISCLOSURE,
        )

    return GpsCheckResult(
        status="UNSUPPORTED_AREA",
        suggested_location_id=None,
        suggested_location_name=None,
        requires_confirmation=False,
        auto_assigned=False,
        distance_km=round(dist_km, 3),
        accuracy_m=round(accuracy_m, 1),
        effective_distance_km=round(effective_km, 3),
        message_en=(
            f"Your location is outside the 10 km Churu demonstration radius ({effective_km:.1f} km). "
            "Please select a pilot area manually."
        ),
        message_hi=(
            f"आपका स्थान चूरू 10 किमी सीमा से बाहर है ({effective_km:.1f} किमी)। "
            "कृपया सूची से अपना क्षेत्र चुनें।"
        ),
        disclosure=MAPPING_DISCLOSURE,
    )
