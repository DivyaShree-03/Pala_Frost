"""T03 real weather ingestion with explicit timestamps, quality checks, and window rules."""
from __future__ import annotations

import csv
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from app.weather.stations import MODEL_MAP, WeatherStation

# Primary overnight window: 18:00 IST (D-1) to 08:00 IST (D)
# In UTC (IST = UTC+05:30): 12:30 UTC (D-1) to 02:30 UTC (D).
# Valid exact top-of-hour UTC timestamps strictly inside 18:00-08:00 IST:
# 13:00Z..23:00Z on D-1 and 00:00Z, 01:00Z, 02:00Z on D.
# Notice 03:00 UTC = 08:30 IST and is strictly EXCLUDED.
IST_OFFSET = timedelta(hours=5, minutes=30)
PRIMARY_OBSERVED_UTC_OFFSETS: tuple[tuple[int, int], ...] = (
    (-1, 15),  # 15:00 UTC (D-1) = 20:30 IST
    (-1, 18),  # 18:00 UTC (D-1) = 23:30 IST
    (-1, 21),  # 21:00 UTC (D-1) = 02:30 IST
    (0, 0),    # 00:00 UTC (D)   = 05:30 IST
)
VALID_GHCNH_QUALITY_CODES = frozenset({"", "1", "5"})


class WeatherIngestionError(RuntimeError):
    """Raised explicitly when upstream weather or observation data is invalid or unavailable."""


@dataclass(frozen=True)
class ForecastPoint:
    station_id: str
    model_id: str
    regime: str  # "single_run" | "previous_runs_day1" | "live_forecast"
    valid_time_utc: str  # ISO8601 UTC ending Z
    temperature_c: float
    init_time_utc: str | None
    assumed_available_utc: str | None
    lead_hours: float | None
    fetched_at_utc: str
    source_url: str
    grid_lat: float
    grid_lon: float
    grid_elevation_m: float


@dataclass(frozen=True)
class ObservationPoint:
    station_id: str
    source: str  # "noaa_ghcnh" | "ogimet_synop"
    observed_at_utc: str  # ISO8601 UTC ending Z
    temperature_c: float | None
    reported_tmin_c: float | None
    tmin_period_note: str | None
    quality_code: str
    report_type: str
    station_lat: float | None
    station_lon: float | None
    fetched_at_utc: str
    source_url: str


Fetcher = Callable[[str, int], tuple[int, str]]


def default_http_fetch(url: str, timeout: int = 25) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-Weather/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise WeatherIngestionError(f"HTTP {exc.code} from {url}") from exc
    except Exception as exc:
        raise WeatherIngestionError(f"Request failed for {url}: {exc}") from exc


def night_utc_bounds(target_night_date: date) -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc] corresponding to 18:00 IST (D-1) .. 08:00 IST (D)."""
    prev_day = target_night_date - timedelta(days=1)
    start_ist = datetime(prev_day.year, prev_day.month, prev_day.day, 18, 0, tzinfo=timezone(IST_OFFSET))
    end_ist = datetime(target_night_date.year, target_night_date.month, target_night_date.day, 8, 0, tzinfo=timezone(IST_OFFSET))
    return start_ist.astimezone(timezone.utc), end_ist.astimezone(timezone.utc)


def decision_cutoff_utc(target_night_date: date) -> datetime:
    """Return 18:00 IST (D-1) = 12:30 UTC (D-1) decision cutoff."""
    return night_utc_bounds(target_night_date)[0]


def is_in_primary_night_window(ts_utc: datetime, target_night_date: date) -> bool:
    """Check strictly if UTC timestamp falls inside [12:30 UTC D-1, 02:30 UTC D]."""
    if ts_utc.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    ts_utc = ts_utc.astimezone(timezone.utc)
    start_utc, end_utc = night_utc_bounds(target_night_date)
    return start_utc <= ts_utc <= end_utc


def expected_primary_observed_timestamps(target_night_date: date) -> tuple[str, ...]:
    """Return the 4 exact synoptic UTC timestamps inside 18:00-08:00 IST."""
    out = []
    for day_offset, hour in PRIMARY_OBSERVED_UTC_OFFSETS:
        d = target_night_date + timedelta(days=day_offset)
        dt = datetime(d.year, d.month, d.day, hour, 0, tzinfo=timezone.utc)
        out.append(dt.isoformat().replace("+00:00", "Z"))
    return tuple(out)


def _parse_iso_utc(raw: str) -> datetime:
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _valid_finite_temp(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < -60.0 or num > 65.0:
        return None
    return num


def parse_open_meteo_hourly_payload(
    *,
    payload_json: str,
    station: WeatherStation,
    model_id: str,
    regime: str,
    value_key: str,
    init_time_utc: datetime | None,
    fetched_at_utc: str,
    source_url: str,
) -> list[ForecastPoint]:
    """Parse an Open-Meteo hourly JSON response into validated UTC ForecastPoints."""
    if model_id not in MODEL_MAP:
        raise WeatherIngestionError(f"Unsupported forecast model: {model_id}")
    try:
        data = json.loads(payload_json)
    except json.JSONDecodeError as exc:
        raise WeatherIngestionError(f"Malformed JSON from {source_url}: {exc}") from exc

    if not isinstance(data, dict) or data.get("error"):
        reason = data.get("reason") if isinstance(data, dict) else "invalid payload"
        raise WeatherIngestionError(f"Open-Meteo error for {model_id}: {reason}")

    hourly = data.get("hourly")
    if not isinstance(hourly, dict):
        raise WeatherIngestionError(f"Missing 'hourly' object for {model_id}")
    times = hourly.get("time")
    values = hourly.get(value_key)
    if not isinstance(times, list) or not isinstance(values, list) or len(times) != len(values):
        raise WeatherIngestionError(f"Missing or mismatched hourly '{value_key}' series for {model_id}")

    grid_lat = float(data["latitude"])
    grid_lon = float(data["longitude"])
    grid_elev = float(data.get("elevation", math.nan))
    if not (math.isfinite(grid_lat) and math.isfinite(grid_lon)):
        raise WeatherIngestionError(f"Invalid grid coordinates for {model_id}")

    model_spec = MODEL_MAP[model_id]
    assumed_avail_iso: str | None = None
    if init_time_utc is not None:
        avail_dt = init_time_utc + timedelta(hours=model_spec.assumed_publication_delay_hours)
        assumed_avail_iso = avail_dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    init_iso = init_time_utc.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if init_time_utc else None

    points: list[ForecastPoint] = []
    for raw_ts, raw_val in zip(times, values):
        temp = _valid_finite_temp(raw_val)
        if temp is None:
            continue
        valid_dt = _parse_iso_utc(str(raw_ts))
        lead_hours = None
        if init_time_utc is not None:
            lead_hours = round((valid_dt - init_time_utc).total_seconds() / 3600.0, 2)
        points.append(
            ForecastPoint(
                station_id=station.station_id,
                model_id=model_id,
                regime=regime,
                valid_time_utc=valid_dt.isoformat().replace("+00:00", "Z"),
                temperature_c=temp,
                init_time_utc=init_iso,
                assumed_available_utc=assumed_avail_iso,
                lead_hours=lead_hours,
                fetched_at_utc=fetched_at_utc,
                source_url=source_url,
                grid_lat=grid_lat,
                grid_lon=grid_lon,
                grid_elevation_m=grid_elev,
            )
        )
    return points


def fetch_open_meteo_single_run(
    station: WeatherStation,
    model_id: str,
    run_init_utc: datetime,
    forecast_days: int = 2,
    fetcher: Fetcher = default_http_fetch,
) -> list[ForecastPoint]:
    """Fetch a genuine historical Single Run initialized at `run_init_utc`."""
    run_utc = run_init_utc.astimezone(timezone.utc)
    run_param = run_utc.strftime("%Y-%m-%dT%H:%M")
    params = urllib.parse.urlencode(
        {
            "latitude": f"{station.latitude:.4f}",
            "longitude": f"{station.longitude:.4f}",
            "hourly": "temperature_2m",
            "models": model_id,
            "run": run_param,
            "forecast_days": str(forecast_days),
            "timezone": "UTC",
        }
    )
    url = f"https://single-runs-api.open-meteo.com/v1/forecast?{params}"
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 25)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    return parse_open_meteo_hourly_payload(
        payload_json=body,
        station=station,
        model_id=model_id,
        regime="single_run",
        value_key="temperature_2m",
        init_time_utc=run_utc,
        fetched_at_utc=fetched_at,
        source_url=url,
    )


def fetch_open_meteo_previous_runs_day1(
    station: WeatherStation,
    model_id: str,
    start_date_utc: date,
    end_date_utc: date,
    fetcher: Fetcher = default_http_fetch,
) -> list[ForecastPoint]:
    """Fetch fixed-lead retrospective benchmark (`temperature_2m_previous_day1`) in UTC."""
    params = urllib.parse.urlencode(
        {
            "latitude": f"{station.latitude:.4f}",
            "longitude": f"{station.longitude:.4f}",
            "hourly": "temperature_2m_previous_day1",
            "models": model_id,
            "start_date": start_date_utc.isoformat(),
            "end_date": end_date_utc.isoformat(),
            "timezone": "UTC",
        }
    )
    url = f"https://previous-runs-api.open-meteo.com/v1/forecast?{params}"
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 25)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    return parse_open_meteo_hourly_payload(
        payload_json=body,
        station=station,
        model_id=model_id,
        regime="previous_runs_day1",
        value_key="temperature_2m_previous_day1",
        init_time_utc=None,
        fetched_at_utc=fetched_at,
        source_url=url,
    )


def fetch_open_meteo_live_forecast(
    station: WeatherStation,
    model_id: str,
    forecast_days: int = 2,
    fetcher: Fetcher = default_http_fetch,
) -> list[ForecastPoint]:
    """Fetch current live forecast (`temperature_2m`) in UTC with explicit fetch timestamp."""
    params = urllib.parse.urlencode(
        {
            "latitude": f"{station.latitude:.4f}",
            "longitude": f"{station.longitude:.4f}",
            "hourly": "temperature_2m",
            "models": model_id,
            "forecast_days": str(forecast_days),
            "timezone": "UTC",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 25)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    return parse_open_meteo_hourly_payload(
        payload_json=body,
        station=station,
        model_id=model_id,
        regime="live_forecast",
        value_key="temperature_2m",
        init_time_utc=None,
        fetched_at_utc=fetched_at,
        source_url=url,
    )


def fetch_open_meteo_point_weather(
    *,
    latitude: float,
    longitude: float,
    target_night_date: date,
    fetcher: Fetcher = default_http_fetch,
) -> dict[str, object]:
    """Fetch genuine current temperature and tonight's min for arbitrary coordinates (not persisted)."""
    params = urllib.parse.urlencode(
        {
            "latitude": f"{latitude:.4f}",
            "longitude": f"{longitude:.4f}",
            "current": "temperature_2m",
            "hourly": "temperature_2m",
            "models": "ecmwf_ifs025",
            "forecast_days": "2",
            "timezone": "UTC",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 15)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise WeatherIngestionError(f"Malformed JSON from Open-Meteo: {exc}") from exc
    if not isinstance(data, dict) or data.get("error"):
        raise WeatherIngestionError(f"Open-Meteo error: {data.get('reason') if isinstance(data, dict) else 'invalid'}")

    cur_block = data.get("current") if isinstance(data.get("current"), dict) else {}
    current_temp = _valid_finite_temp(cur_block.get("temperature_2m"))
    current_time = str(cur_block.get("time")) if cur_block.get("time") else None

    hourly = data.get("hourly") if isinstance(data.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    vals = hourly.get("temperature_2m") or []
    night_temps: list[float] = []
    for raw_ts, raw_v in zip(times, vals):
        v = _valid_finite_temp(raw_v)
        if v is None:
            continue
        dt = _parse_iso_utc(str(raw_ts))
        if is_in_primary_night_window(dt, target_night_date):
            night_temps.append(v)

    return {
        "current_temperature_c": round(current_temp, 1) if current_temp is not None else None,
        "current_observed_time_utc": current_time,
        "tonight_min_c": round(min(night_temps), 1) if night_temps else None,
        "fetched_at_utc": fetched_at,
        "model_id": "ecmwf_ifs025",
    }


def parse_ghcnh_psv(
    *,
    psv_text: str,
    station: WeatherStation,
    fetched_at_utc: str,
    source_url: str,
    allowed_quality_codes: frozenset[str] = VALID_GHCNH_QUALITY_CODES,
) -> list[ObservationPoint]:
    """Parse NOAA GHCN-Hourly PSV rows into verified UTC ObservationPoints."""
    lines = [ln for ln in psv_text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise WeatherIngestionError(f"Empty or header-only GHCNh PSV from {source_url}")
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter="|")
    required = {"STATION", "DATE", "LATITUDE", "LONGITUDE", "temperature", "temperature_Quality_Code"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise WeatherIngestionError(f"Missing required GHCNh columns in {source_url}")

    points: list[ObservationPoint] = []
    for row in reader:
        row_station = (row.get("STATION") or "").strip()
        if row_station != station.ghcnh_id:
            raise WeatherIngestionError(
                f"Station mismatch in GHCNh payload: expected {station.ghcnh_id}, got {row_station!r}"
            )
        obs_dt = _parse_iso_utc(row["DATE"])
        qc = (row.get("temperature_Quality_Code") or "").strip()
        raw_temp = (row.get("temperature") or "").strip()
        temp: float | None = None
        if raw_temp != "" and qc in allowed_quality_codes:
            temp = _valid_finite_temp(raw_temp)
        lat = _valid_finite_coord(row.get("LATITUDE"))
        lon = _valid_finite_coord(row.get("LONGITUDE"))
        points.append(
            ObservationPoint(
                station_id=station.station_id,
                source="noaa_ghcnh",
                observed_at_utc=obs_dt.isoformat().replace("+00:00", "Z"),
                temperature_c=temp,
                reported_tmin_c=None,
                tmin_period_note=None,
                quality_code=qc if qc else "UNCHECKED",
                report_type=(row.get("temperature_Report_Type") or "").strip() or "UNKNOWN",
                station_lat=lat,
                station_lon=lon,
                fetched_at_utc=fetched_at_utc,
                source_url=source_url,
            )
        )
    return points


def _valid_finite_coord(raw: str | None) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        v = float(raw)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def fetch_noaa_ghcnh_year(
    station: WeatherStation,
    year: int,
    fetcher: Fetcher = default_http_fetch,
) -> list[ObservationPoint]:
    """Download and parse NOAA GHCNh yearly PSV file for `station`."""
    url = (
        "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/"
        f"hourly/access/by-year/{year}/psv/GHCNh_{station.ghcnh_id}_{year}.psv"
    )
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 35)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    return parse_ghcnh_psv(
        psv_text=body,
        station=station,
        fetched_at_utc=fetched_at,
        source_url=url,
    )


def parse_ogimet_synop(
    *,
    synop_text: str,
    station: WeatherStation,
    fetched_at_utc: str,
    source_url: str,
) -> list[ObservationPoint]:
    """Parse Ogimet WMO SYNOP CSV lines (`WMO,YYYY,MM,DD,HH,MI,AAXX ...`)."""
    points: list[ObservationPoint] = []
    for raw_line in synop_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(",", 6)
        if len(parts) < 7:
            continue
        wmo, yyyy, mm, dd, hh, mi, msg = parts
        if wmo.strip() != station.wmo_id:
            continue
        if " NIL=" in msg or "AAXX" not in msg:
            continue
        obs_dt = datetime(int(yyyy), int(mm), int(dd), int(hh), int(mi), tzinfo=timezone.utc)
        tokens = msg.rstrip("=").split()
        t_air: float | None = None
        t_min: float | None = None
        in_sec3 = False
        for tok in tokens:
            if tok == "333":
                in_sec3 = True
                continue
            if tok == "555":
                break
            if not in_sec3 and re.fullmatch(r"1[01]\d{3}", tok):
                sign = -1.0 if tok[1] == "1" else 1.0
                t_air = _valid_finite_temp(sign * int(tok[2:]) / 10.0)
            elif in_sec3 and re.fullmatch(r"2[01]\d{3}", tok):
                sign = -1.0 if tok[1] == "1" else 1.0
                t_min = _valid_finite_temp(sign * int(tok[2:]) / 10.0)
        tmin_note = (
            "WMO Section 3 group 2sTTT reported at 03:00 UTC (08:30 IST); measurement window ends 30 min after 08:00 IST."
            if (t_min is not None and int(hh) == 3)
            else None
        )
        points.append(
            ObservationPoint(
                station_id=station.station_id,
                source="ogimet_synop",
                observed_at_utc=obs_dt.isoformat().replace("+00:00", "Z"),
                temperature_c=t_air,
                reported_tmin_c=t_min,
                tmin_period_note=tmin_note,
                quality_code="SYNOP_AAXX",
                report_type="AAXX",
                station_lat=station.latitude,
                station_lon=station.longitude,
                fetched_at_utc=fetched_at_utc,
                source_url=source_url,
            )
        )
    return points


def fetch_ogimet_synop(
    station: WeatherStation,
    begin_utc: datetime,
    end_utc: datetime,
    fetcher: Fetcher = default_http_fetch,
    polite_delay_s: float = 0.0,
) -> list[ObservationPoint]:
    """Fetch Ogimet SYNOP archive for `station` over [begin_utc, end_utc]."""
    if polite_delay_s > 0:
        time.sleep(polite_delay_s)
    b_str = begin_utc.astimezone(timezone.utc).strftime("%Y%m%d%H%M")
    e_str = end_utc.astimezone(timezone.utc).strftime("%Y%m%d%H%M")
    url = f"https://www.ogimet.com/cgi-bin/getsynop?block={station.wmo_id}&begin={b_str}&end={e_str}"
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    status, body = fetcher(url, 25)
    if status != 200:
        raise WeatherIngestionError(f"Unexpected HTTP {status} from {url}")
    if "Sorry" in body or "Wait" in body[:120]:
        raise WeatherIngestionError(f"Ogimet rate limit / error response from {url}: {body[:120]}")
    return parse_ogimet_synop(
        synop_text=body,
        station=station,
        fetched_at_utc=fetched_at,
        source_url=url,
    )
