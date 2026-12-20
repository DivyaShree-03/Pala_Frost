"""T08 official AGMARKNET (data.gov.in) market integration with caching and strict validation."""
from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

AGMARKNET_PORTAL_URL = "https://agmarknet.gov.in/"
DATA_GOV_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
DATA_GOV_ENDPOINT = f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
CACHE_TTL_SECONDS = 1800  # 30 minutes
DEFAULT_PRICE_UNIT = "INR/Quintal"

_CACHE_LOCK = threading.Lock()
_MARKET_CACHE: dict[str, tuple[float, "MarketInfoResponse"]] = {}

HttpJsonGetter = Callable[[str, int], tuple[int, str]]


@dataclass(frozen=True)
class MarketRecord:
    crop: str
    mandi: str
    district: str
    state: str
    variety: str
    grade: str
    modal_price: float
    min_price: float | None
    max_price: float | None
    unit: str
    reported_date: str
    source: str
    is_highest_comparable: bool = False


@dataclass(frozen=True)
class HighestComparableNote:
    crop: str
    variety: str
    grade: str
    reported_date: str
    mandi: str
    modal_price: float
    unit: str
    compared_markets_count: int


@dataclass(frozen=True)
class MarketInfoResponse:
    commodity: str
    source_name: str
    official_url: str
    status: str  # "live_records_available" | "official_link_available" | "official_link_unreachable"
    scope: str  # "district" | "rajasthan_wide" | "unavailable"
    requested_district: str | None
    http_status: int | None
    checked_at_utc: str
    prices_retrieved: bool
    records: tuple[MarketRecord, ...]
    highest_comparable: HighestComparableNote | None
    message_en: str
    message_hi: str


def clear_market_cache() -> None:
    with _CACHE_LOCK:
        _MARKET_CACHE.clear()


def _read_api_key() -> str:
    direct = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
    if direct:
        return direct
    root_dir = Path(__file__).resolve().parent.parent.parent.parent
    for env_path in (root_dir / "backend" / ".env", root_dir / ".env"):
        if env_path.is_file():
            try:
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#") or "=" not in stripped:
                        continue
                    k, v = stripped.split("=", 1)
                    if k.strip() == "DATA_GOV_IN_API_KEY":
                        val = v.strip().strip('"').strip("'")
                        if val:
                            return val
            except OSError:
                continue
    return ""


def _default_http_get(url: str, timeout: int = 10) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-Market/0.4"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


def _fetch_with_retry(url: str, getter: HttpJsonGetter, timeout: int = 10) -> tuple[int, str]:
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            return getter(url, timeout)
        except urllib.error.HTTPError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.5)
    assert last_exc is not None
    raise last_exc


def _parse_positive_float(raw: object) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val <= 0.0:
        return None
    return round(val, 2)


def _parse_date_key(arrival_date: str) -> tuple[int, int, int]:
    # AGMARKNET uses dd/mm/yyyy; fall back safely on YYYY-MM-DD
    text = arrival_date.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(text, fmt)
            return (dt.year, dt.month, dt.day)
        except ValueError:
            continue
    return (0, 0, 0)


def _is_mustard(crop_name: str) -> bool:
    low = crop_name.lower()
    return any(tok in low for tok in ("mustard", "rapeseed", "sarson", "rai"))


def parse_agmarknet_records(raw_records: list[dict]) -> list[MarketRecord]:
    """Validate complete AGMARKNET fields and discard incomplete/non-positive records."""
    valid: list[MarketRecord] = []
    for item in raw_records:
        if not isinstance(item, dict):
            continue
        crop = str(item.get("commodity") or "").strip()
        mandi = str(item.get("market") or "").strip()
        district = str(item.get("district") or "").strip()
        state = str(item.get("state") or "").strip()
        variety = str(item.get("variety") or "Other").strip()
        grade = str(item.get("grade") or "FAQ").strip()
        arrival_date = str(item.get("arrival_date") or "").strip()
        modal_price = _parse_positive_float(item.get("modal_price"))
        if not (crop and mandi and arrival_date and modal_price is not None):
            continue
        if _parse_date_key(arrival_date) == (0, 0, 0):
            continue
        unit = str(item.get("price_unit") or DEFAULT_PRICE_UNIT).strip() or DEFAULT_PRICE_UNIT
        valid.append(
            MarketRecord(
                crop=crop,
                mandi=mandi,
                district=district,
                state=state,
                variety=variety,
                grade=grade,
                modal_price=modal_price,
                min_price=_parse_positive_float(item.get("min_price")),
                max_price=_parse_positive_float(item.get("max_price")),
                unit=unit,
                reported_date=arrival_date,
                source="AGMARKNET (data.gov.in)",
            )
        )
    return valid


def _select_top_crops_and_comparable(
    records: list[MarketRecord],
) -> tuple[tuple[MarketRecord, ...], HighestComparableNote | None]:
    # Sort newest date first, mustard priority first, then modal_price desc
    ordered = sorted(
        records,
        key=lambda r: (
            1 if _is_mustard(r.crop) else 0,
            _parse_date_key(r.reported_date),
            r.modal_price,
        ),
        reverse=True,
    )

    # Identify highest reported modal price across >=2 markets for identical (crop, variety, grade, date, unit)
    groups: dict[tuple[str, str, str, str, str], list[MarketRecord]] = {}
    for rec in ordered:
        key = (
            rec.crop.lower(),
            rec.variety.lower(),
            rec.grade.lower(),
            rec.reported_date,
            rec.unit.lower(),
        )
        groups.setdefault(key, []).append(rec)

    comparable_note: HighestComparableNote | None = None
    best_group: list[MarketRecord] | None = None
    # Prefer mustard comparable group first, otherwise largest comparable group with newest date
    for key, grp in sorted(
        groups.items(),
        key=lambda kv: (
            1 if _is_mustard(kv[0][0]) else 0,
            _parse_date_key(kv[0][3]),
            len({g.mandi.lower() for g in kv[1]}),
        ),
        reverse=True,
    ):
        distinct_mandis = {g.mandi.lower() for g in grp}
        if len(distinct_mandis) >= 2:
            best_group = grp
            break

    top_record_for_group: MarketRecord | None = None
    if best_group:
        top_record_for_group = max(best_group, key=lambda r: r.modal_price)
        comparable_note = HighestComparableNote(
            crop=top_record_for_group.crop,
            variety=top_record_for_group.variety,
            grade=top_record_for_group.grade,
            reported_date=top_record_for_group.reported_date,
            mandi=top_record_for_group.mandi,
            modal_price=top_record_for_group.modal_price,
            unit=top_record_for_group.unit,
            compared_markets_count=len({g.mandi.lower() for g in best_group}),
        )

    # Pick up to 10 distinct crops (prioritizing mustard, and retaining comparable winner first)
    selected: list[MarketRecord] = []
    seen_crops: set[str] = set()
    if top_record_for_group is not None:
        selected.append(
            MarketRecord(
                **{**top_record_for_group.__dict__, "is_highest_comparable": True}
            )
        )
        seen_crops.add(top_record_for_group.crop.lower())

    for rec in ordered:
        c_key = rec.crop.lower()
        if c_key in seen_crops:
            continue
        seen_crops.add(c_key)
        selected.append(rec)
        if len(selected) >= 10:
            break

    return tuple(selected), comparable_note


def get_mustard_market_info(
    *,
    district: str | None = None,
    getter: HttpJsonGetter = _default_http_get,
    api_key_override: str | None = None,
) -> MarketInfoResponse:
    """Fetch Rajasthan / district AGMARKNET records via data.gov.in; never fabricate prices."""
    clean_district = (district or "").strip() or None
    cache_key = f"Rajasthan:{clean_district or 'ALL'}"
    now_mono = time.monotonic()

    with _CACHE_LOCK:
        cached = _MARKET_CACHE.get(cache_key)
        if cached and (now_mono - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1]

    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    api_key = (api_key_override if api_key_override is not None else _read_api_key()).strip()

    if api_key:
        try:
            records: list[MarketRecord] = []
            scope = "unavailable"
            http_status: int | None = None

            if clean_district:
                q_dist = urllib.parse.urlencode(
                    {
                        "api-key": api_key,
                        "format": "json",
                        "limit": "100",
                        "filters[state]": "Rajasthan",
                        "filters[district]": clean_district,
                    }
                )
                status, body = _fetch_with_retry(f"{DATA_GOV_ENDPOINT}?{q_dist}", getter, 10)
                http_status = status
                if status == 200:
                    payload = json.loads(body)
                    records = parse_agmarknet_records(payload.get("records", []))
                    if records:
                        scope = "district"

            if not records:
                q_state = urllib.parse.urlencode(
                    {
                        "api-key": api_key,
                        "format": "json",
                        "limit": "100",
                        "filters[state]": "Rajasthan",
                    }
                )
                status, body = _fetch_with_retry(f"{DATA_GOV_ENDPOINT}?{q_state}", getter, 10)
                http_status = status
                if status == 200:
                    payload = json.loads(body)
                    records = parse_agmarknet_records(payload.get("records", []))
                    if records:
                        scope = "rajasthan_wide"

            if records:
                top_records, comparable = _select_top_crops_and_comparable(records)
                if scope == "district" and clean_district:
                    msg_en = f"Showing verified AGMARKNET mandi records for {clean_district}, Rajasthan."
                    msg_hi = f"{clean_district}, राजस्थान के लिए सत्यापित AGMARKNET मंडी भाव।"
                else:
                    msg_en = (
                        f"No recent records for {clean_district}; showing Rajasthan-wide AGMARKNET prices."
                        if clean_district
                        else "Showing Rajasthan-wide verified AGMARKNET mandi prices."
                    )
                    msg_hi = (
                        f"{clean_district} जिले का डेटा उपलब्ध नहीं है; पूरे राजस्थान के AGMARKNET भाव दिखाए गए हैं।"
                        if clean_district
                        else "पूरे राजस्थान के सत्यापित AGMARKNET मंडी भाव।"
                    )
                resp = MarketInfoResponse(
                    commodity="Mustard",
                    source_name="AGMARKNET (data.gov.in)",
                    official_url=AGMARKNET_PORTAL_URL,
                    status="live_records_available",
                    scope=scope,
                    requested_district=clean_district,
                    http_status=http_status,
                    checked_at_utc=checked_at,
                    prices_retrieved=True,
                    records=top_records,
                    highest_comparable=comparable,
                    message_en=msg_en,
                    message_hi=msg_hi,
                )
                with _CACHE_LOCK:
                    _MARKET_CACHE[cache_key] = (now_mono, resp)
                return resp
        except Exception:
            # Never expose API key or raw query URL in error/fallback responses.
            pass

    # Approved fallback: verify official AGMARKNET portal link without inventing prices
    try:
        portal_status, _ = _fetch_with_retry(AGMARKNET_PORTAL_URL, getter, 8)
        reachable = 200 <= portal_status < 400
        resp = MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
            official_url=AGMARKNET_PORTAL_URL,
            status="official_link_available" if reachable else "official_link_unreachable",
            scope="unavailable",
            requested_district=clean_district,
            http_status=portal_status,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            message_en=(
                "Live mandi price records are currently unavailable from the backend feed. "
                "Open the official AGMARKNET portal for dated Rajasthan prices."
            ),
            message_hi=(
                "अभी लाइव मंडी भाव प्राप्त नहीं हो सके। ताज़ा राजस्थान भाव देखने के लिए आधिकारिक AGMARKNET पोर्टल खोलें।"
            ),
        )
    except Exception:
        resp = MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
            official_url=AGMARKNET_PORTAL_URL,
            status="official_link_unreachable",
            scope="unavailable",
            requested_district=clean_district,
            http_status=None,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            message_en=(
                "Official AGMARKNET portal could not be reached right now. "
                "No prices are invented; try again when online."
            ),
            message_hi=(
                "अभी आधिकारिक AGMARKNET पोर्टल तक पहुंच नहीं हो सकी। कोई नकली भाव नहीं दिखाया गया है; इंटरनेट होने पर पुनः प्रयास करें।"
            ),
        )
    return resp
