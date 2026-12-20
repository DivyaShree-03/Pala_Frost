"""T08 official AGMARKNET (data.gov.in) market integration with caching and strict validation."""
from __future__ import annotations

import json
import math
import os
import socket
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
UPSTREAM_TIMEOUT_SECONDS = 7
OVERALL_MARKET_BUDGET_SECONDS = 19.0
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
    status: str  # live_records_available | no_matching_records | missing_api_key | upstream_timeout | upstream_error
    reason_code: str
    api_key_configured: bool
    scope: str  # district | rajasthan_wide | unavailable
    requested_district: str | None
    http_status: int | None
    checked_at_utc: str
    prices_retrieved: bool
    records: tuple[MarketRecord, ...]
    highest_comparable: HighestComparableNote | None
    message_en: str
    message_hi: str
    portal_reachable: bool | None = None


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


def is_api_key_configured() -> bool:
    """Return whether DATA_GOV_IN_API_KEY is available without revealing its value."""
    return bool(_read_api_key())


def _default_http_get(url: str, timeout: int = UPSTREAM_TIMEOUT_SECONDS) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-Market/0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


def _is_timeout_exc(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(
        exc.reason, (TimeoutError, socket.timeout)
    ):
        return True
    msg = str(exc).lower()
    return "timed out" in msg or "timeout" in msg


def _fetch_with_retry(
    url: str,
    getter: HttpJsonGetter,
    timeout: int = UPSTREAM_TIMEOUT_SECONDS,
) -> tuple[int, str]:
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            return getter(url, timeout)
        except urllib.error.HTTPError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.3)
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
    # Sort mustard priority first, newest date first, then modal_price desc
    ordered = sorted(
        records,
        key=lambda r: (
            1 if _is_mustard(r.crop) else 0,
            _parse_date_key(r.reported_date),
            r.modal_price,
        ),
        reverse=True,
    )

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


def _probe_official_portal(getter: HttpJsonGetter) -> tuple[bool, int | None]:
    try:
        portal_status, _ = getter(AGMARKNET_PORTAL_URL, 4)
        return (200 <= portal_status < 400), portal_status
    except urllib.error.HTTPError as exc:
        return False, int(exc.code)
    except Exception:
        return False, None


def get_mustard_market_info(
    *,
    district: str | None = None,
    refresh: bool = False,
    getter: HttpJsonGetter = _default_http_get,
    api_key_override: str | None = None,
) -> MarketInfoResponse:
    """Fetch Rajasthan / district AGMARKNET records via data.gov.in; never fabricate prices."""
    clean_district = (district or "").strip() or None
    cache_key = f"Rajasthan:{clean_district or 'ALL'}"
    now_mono = time.monotonic()

    if not refresh:
        with _CACHE_LOCK:
            cached = _MARKET_CACHE.get(cache_key)
            if cached and (now_mono - cached[0]) < CACHE_TTL_SECONDS:
                return cached[1]

    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    api_key = (api_key_override if api_key_override is not None else _read_api_key()).strip()

    if not api_key:
        reachable, portal_status = _probe_official_portal(getter)
        return MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
            official_url=AGMARKNET_PORTAL_URL,
            status="missing_api_key",
            reason_code="missing_api_key",
            api_key_configured=False,
            scope="unavailable",
            requested_district=clean_district,
            http_status=portal_status,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            portal_reachable=reachable,
            message_en=(
                "Backend DATA_GOV_IN_API_KEY is not configured. Add it to backend environment to fetch "
                "live AGMARKNET prices, or open the official portal."
            ),
            message_hi=(
                "बैकएंड सर्वर पर DATA_GOV_IN_API_KEY सेट नहीं है। लाइव मंडी भाव के लिए कुंजी सेट करें या आधिकारिक AGMARKNET पोर्टल खोलें।"
            ),
        )

    started_mono = time.monotonic()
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
            status, body = _fetch_with_retry(
                f"{DATA_GOV_ENDPOINT}?{q_dist}", getter, UPSTREAM_TIMEOUT_SECONDS
            )
            http_status = status
            if status >= 400:
                raise urllib.error.HTTPError(
                    DATA_GOV_ENDPOINT, status, f"HTTP {status}", hdrs=None, fp=None
                )
            payload = json.loads(body)
            records = parse_agmarknet_records(payload.get("records", []))
            if records:
                scope = "district"

        if not records and (time.monotonic() - started_mono) < OVERALL_MARKET_BUDGET_SECONDS:
            q_state = urllib.parse.urlencode(
                {
                    "api-key": api_key,
                    "format": "json",
                    "limit": "100",
                    "filters[state]": "Rajasthan",
                }
            )
            status, body = _fetch_with_retry(
                f"{DATA_GOV_ENDPOINT}?{q_state}", getter, UPSTREAM_TIMEOUT_SECONDS
            )
            http_status = status
            if status >= 400:
                raise urllib.error.HTTPError(
                    DATA_GOV_ENDPOINT, status, f"HTTP {status}", hdrs=None, fp=None
                )
            payload = json.loads(body)
            state_records = parse_agmarknet_records(payload.get("records", []))
            if clean_district and state_records:
                # Also catch case/whitespace district variants inside state feed
                matched_dist = [
                    r for r in state_records if r.district.strip().lower() == clean_district.lower()
                ]
                if matched_dist:
                    records = matched_dist
                    scope = "district"
                else:
                    records = state_records
                    scope = "rajasthan_wide"
            elif state_records:
                records = state_records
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
                reason_code="ok",
                api_key_configured=True,
                scope=scope,
                requested_district=clean_district,
                http_status=http_status,
                checked_at_utc=checked_at,
                prices_retrieved=True,
                records=top_records,
                highest_comparable=comparable,
                portal_reachable=True,
                message_en=msg_en,
                message_hi=msg_hi,
            )
            with _CACHE_LOCK:
                _MARKET_CACHE[cache_key] = (time.monotonic(), resp)
            return resp

        # HTTP 200 returned, but zero valid dated crop records matched
        return MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (data.gov.in)",
            official_url=AGMARKNET_PORTAL_URL,
            status="no_matching_records",
            reason_code="no_matching_records",
            api_key_configured=True,
            scope="unavailable",
            requested_district=clean_district,
            http_status=http_status,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            portal_reachable=True,
            message_en=(
                f"No dated AGMARKNET crop records were returned for {clean_district or 'Rajasthan'} right now."
            ),
            message_hi=(
                f"{clean_district or 'राजस्थान'} के लिए अभी कोई ताज़ा AGMARKNET फसल भाव नहीं मिला।"
            ),
        )

    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        reason = f"upstream_http_{code}"
        if code in (401, 403):
            msg_en = f"AGMARKNET rejected backend credentials (HTTP {code}). Check DATA_GOV_IN_API_KEY."
            msg_hi = f"AGMARKNET ने सर्वर API कुंजी अस्वीकार की (HTTP {code})। कुंजी की जांच करें।"
        else:
            msg_en = f"AGMARKNET upstream returned HTTP {code}. Tap Retry or open the official portal."
            msg_hi = f"AGMARKNET सर्वर से त्रुटि (HTTP {code}) मिली। पुनः प्रयास करें या आधिकारिक पोर्टल खोलें।"
        return MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (data.gov.in)",
            official_url=AGMARKNET_PORTAL_URL,
            status="upstream_error",
            reason_code=reason,
            api_key_configured=True,
            scope="unavailable",
            requested_district=clean_district,
            http_status=code,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            portal_reachable=None,
            message_en=msg_en,
            message_hi=msg_hi,
        )

    except Exception as exc:
        if _is_timeout_exc(exc):
            return MarketInfoResponse(
                commodity="Mustard",
                source_name="AGMARKNET (data.gov.in)",
                official_url=AGMARKNET_PORTAL_URL,
                status="upstream_timeout",
                reason_code="upstream_timeout",
                api_key_configured=True,
                scope="unavailable",
                requested_district=clean_district,
                http_status=None,
                checked_at_utc=checked_at,
                prices_retrieved=False,
                records=(),
                highest_comparable=None,
                portal_reachable=None,
                message_en="AGMARKNET service timed out before responding. Tap Retry or open the official portal.",
                message_hi="AGMARKNET सेवा से जवाब मिलने में समय समाप्त हो गया। पुनः प्रयास करें या आधिकारिक पोर्टल खोलें।",
            )
        return MarketInfoResponse(
            commodity="Mustard",
            source_name="AGMARKNET (data.gov.in)",
            official_url=AGMARKNET_PORTAL_URL,
            status="upstream_error",
            reason_code="upstream_error",
            api_key_configured=True,
            scope="unavailable",
            requested_district=clean_district,
            http_status=None,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            highest_comparable=None,
            portal_reachable=None,
            message_en="Unable to fetch live AGMARKNET feed due to an upstream or network error. Tap Retry.",
            message_hi="नेटवर्क या AGMARKNET सर्वर त्रुटि के कारण मंडी भाव नहीं मिल सके। पुनः प्रयास करें।",
        )
