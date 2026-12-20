"""Cloud AGMARKNET (data.gov.in) proxy helper with SSM SecureString support and bounded budget."""
from __future__ import annotations

import json
import math
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Callable

AGMARKNET_PORTAL_URL = "https://agmarknet.gov.in/"
DATA_GOV_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
DATA_GOV_ENDPOINT = f"https://api.data.gov.in/resource/{DATA_GOV_RESOURCE_ID}"
UPSTREAM_TIMEOUT_SECONDS = 7
OVERALL_BUDGET_SECONDS = 19.0
DEFAULT_PRICE_UNIT = "INR/Quintal"

_SSM_KEY_CACHE: dict[str, str] = {}

HttpJsonGetter = Callable[[str, int], tuple[int, str]]


def _default_get(url: str, timeout: int = UPSTREAM_TIMEOUT_SECONDS) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-CloudMarket/0.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


def _resolve_api_key(
    api_key_override: str | None = None,
    ssm_client: object | None = None,
) -> str:
    if api_key_override is not None:
        return api_key_override.strip()
    direct = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
    if direct:
        return direct
    param_name = os.getenv("DATA_GOV_IN_SSM_PARAM", "").strip()
    if not param_name:
        return ""
    if param_name in _SSM_KEY_CACHE:
        return _SSM_KEY_CACHE[param_name]
    try:
        client = ssm_client
        if client is None:
            import boto3

            client = boto3.client("ssm")
        res = client.get_parameter(Name=param_name, WithDecryption=True)
        val = str((res.get("Parameter") or {}).get("Value") or "").strip()
        if val:
            _SSM_KEY_CACHE[param_name] = val
        return val
    except Exception:
        return ""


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


def parse_agmarknet_records(raw_records: list[dict]) -> list[dict]:
    valid: list[dict] = []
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
            {
                "crop": crop,
                "mandi": mandi,
                "district": district,
                "state": state,
                "variety": variety,
                "grade": grade,
                "modal_price": modal_price,
                "min_price": _parse_positive_float(item.get("min_price")),
                "max_price": _parse_positive_float(item.get("max_price")),
                "unit": unit,
                "reported_date": arrival_date,
                "source": "AGMARKNET (data.gov.in)",
                "is_highest_comparable": False,
            }
        )
    return valid


def _select_top_crops(records: list[dict]) -> tuple[list[dict], dict | None]:
    ordered = sorted(
        records,
        key=lambda r: (
            1 if _is_mustard(r["crop"]) else 0,
            _parse_date_key(r["reported_date"]),
            r["modal_price"],
        ),
        reverse=True,
    )
    groups: dict[tuple[str, str, str, str, str], list[dict]] = {}
    for rec in ordered:
        key = (
            rec["crop"].lower(),
            rec["variety"].lower(),
            rec["grade"].lower(),
            rec["reported_date"],
            rec["unit"].lower(),
        )
        groups.setdefault(key, []).append(rec)

    comparable: dict | None = None
    best_winner: dict | None = None
    for key, grp in sorted(
        groups.items(),
        key=lambda kv: (
            1 if _is_mustard(kv[0][0]) else 0,
            _parse_date_key(kv[0][3]),
            len({g["mandi"].lower() for g in kv[1]}),
        ),
        reverse=True,
    ):
        distinct_mandis = {g["mandi"].lower() for g in grp}
        if len(distinct_mandis) >= 2:
            best_winner = max(grp, key=lambda r: r["modal_price"])
            comparable = {
                "crop": best_winner["crop"],
                "variety": best_winner["variety"],
                "grade": best_winner["grade"],
                "reported_date": best_winner["reported_date"],
                "mandi": best_winner["mandi"],
                "modal_price": best_winner["modal_price"],
                "unit": best_winner["unit"],
                "compared_markets_count": len(distinct_mandis),
            }
            break

    selected: list[dict] = []
    seen_crops: set[str] = set()
    if best_winner is not None:
        selected.append({**best_winner, "is_highest_comparable": True})
        seen_crops.add(best_winner["crop"].lower())

    for rec in ordered:
        c_key = rec["crop"].lower()
        if c_key in seen_crops:
            continue
        seen_crops.add(c_key)
        selected.append(rec)
        if len(selected) >= 10:
            break
    return selected, comparable


def _build_success_payload(
    *,
    records: list[dict],
    scope: str,
    requested_district: str | None,
    http_status: int | None,
    checked_at: str,
) -> dict:
    top, comparable = _select_top_crops(records)
    return {
        "commodity": "Mustard",
        "source_name": "AGMARKNET (data.gov.in)",
        "official_url": AGMARKNET_PORTAL_URL,
        "status": "live_records_available",
        "reason_code": "ok",
        "api_key_configured": True,
        "scope": scope,
        "requested_district": requested_district,
        "http_status": http_status,
        "checked_at_utc": checked_at,
        "prices_retrieved": True,
        "records": top,
        "highest_comparable": comparable,
        "message_en": (
            f"Showing verified AGMARKNET records for {requested_district}."
            if scope == "district" and requested_district
            else "Showing Rajasthan-wide verified AGMARKNET mandi prices."
        ),
        "message_hi": (
            f"{requested_district} के सत्यापित AGMARKNET मंडी भाव।"
            if scope == "district" and requested_district
            else "पूरे राजस्थान के सत्यापित AGMARKNET मंडी भाव।"
        ),
    }


def _missing_key_payload(clean_district: str | None, checked_at: str) -> dict:
    return {
        "commodity": "Mustard",
        "source_name": "AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
        "official_url": AGMARKNET_PORTAL_URL,
        "status": "missing_api_key",
        "reason_code": "missing_api_key",
        "api_key_configured": False,
        "scope": "unavailable",
        "requested_district": clean_district,
        "http_status": None,
        "checked_at_utc": checked_at,
        "prices_retrieved": False,
        "records": [],
        "highest_comparable": None,
        "message_en": "Backend DATA_GOV_IN_API_KEY is not configured.",
        "message_hi": "बैकएंड सर्वर पर DATA_GOV_IN_API_KEY सेट नहीं है।",
    }


def fetch_market_prices(
    *,
    district: str | None = None,
    getter: HttpJsonGetter = _default_get,
    api_key_override: str | None = None,
    ssm_client: object | None = None,
) -> dict:
    clean_district = (district or "").strip() or None
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    api_key = _resolve_api_key(api_key_override, ssm_client=ssm_client)
    if not api_key:
        return _missing_key_payload(clean_district, checked_at)

    started = time.monotonic()
    try:
        records: list[dict] = []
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
            http_status, body = getter(f"{DATA_GOV_ENDPOINT}?{q_dist}", UPSTREAM_TIMEOUT_SECONDS)
            if http_status >= 400:
                raise urllib.error.HTTPError(
                    DATA_GOV_ENDPOINT, http_status, f"HTTP {http_status}", hdrs=None, fp=None
                )
            records = parse_agmarknet_records(json.loads(body).get("records", []))
            if records:
                scope = "district"

        if not records and (time.monotonic() - started) < OVERALL_BUDGET_SECONDS:
            q_state = urllib.parse.urlencode(
                {
                    "api-key": api_key,
                    "format": "json",
                    "limit": "100",
                    "filters[state]": "Rajasthan",
                }
            )
            http_status, body = getter(f"{DATA_GOV_ENDPOINT}?{q_state}", UPSTREAM_TIMEOUT_SECONDS)
            if http_status >= 400:
                raise urllib.error.HTTPError(
                    DATA_GOV_ENDPOINT, http_status, f"HTTP {http_status}", hdrs=None, fp=None
                )
            state_records = parse_agmarknet_records(json.loads(body).get("records", []))
            if clean_district and state_records:
                matched = [
                    r for r in state_records if r["district"].strip().lower() == clean_district.lower()
                ]
                if matched:
                    records = matched
                    scope = "district"
                else:
                    records = state_records
                    scope = "rajasthan_wide"
            elif state_records:
                records = state_records
                scope = "rajasthan_wide"

        if records:
            return _build_success_payload(
                records=records,
                scope=scope,
                requested_district=clean_district,
                http_status=http_status,
                checked_at=checked_at,
            )

        return {
            "commodity": "Mustard",
            "source_name": "AGMARKNET (data.gov.in)",
            "official_url": AGMARKNET_PORTAL_URL,
            "status": "no_matching_records",
            "reason_code": "no_matching_records",
            "api_key_configured": True,
            "scope": "unavailable",
            "requested_district": clean_district,
            "http_status": http_status,
            "checked_at_utc": checked_at,
            "prices_retrieved": False,
            "records": [],
            "highest_comparable": None,
            "message_en": "No dated AGMARKNET crop records matched right now.",
            "message_hi": "अभी कोई ताज़ा AGMARKNET फसल भाव नहीं मिला।",
        }
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        return {
            "commodity": "Mustard",
            "source_name": "AGMARKNET (data.gov.in)",
            "official_url": AGMARKNET_PORTAL_URL,
            "status": "upstream_error",
            "reason_code": f"upstream_http_{code}",
            "api_key_configured": True,
            "scope": "unavailable",
            "requested_district": clean_district,
            "http_status": code,
            "checked_at_utc": checked_at,
            "prices_retrieved": False,
            "records": [],
            "highest_comparable": None,
            "message_en": f"AGMARKNET upstream returned HTTP {code}.",
            "message_hi": f"AGMARKNET सर्वर से त्रुटि (HTTP {code}) मिली।",
        }
    except Exception as exc:
        is_to = isinstance(exc, (TimeoutError, socket.timeout)) or "timed out" in str(exc).lower()
        return {
            "commodity": "Mustard",
            "source_name": "AGMARKNET (data.gov.in)",
            "official_url": AGMARKNET_PORTAL_URL,
            "status": "upstream_timeout" if is_to else "upstream_error",
            "reason_code": "upstream_timeout" if is_to else "upstream_error",
            "api_key_configured": True,
            "scope": "unavailable",
            "requested_district": clean_district,
            "http_status": None,
            "checked_at_utc": checked_at,
            "prices_retrieved": False,
            "records": [],
            "highest_comparable": None,
            "message_en": "AGMARKNET request timed out." if is_to else "Unable to reach AGMARKNET feed.",
            "message_hi": "AGMARKNET अनुरोध का समय समाप्त हो गया।" if is_to else "AGMARKNET से संपर्क नहीं हो सका।",
        }


def fetch_rajasthan_market_bundle(
    *,
    districts: list[str],
    getter: HttpJsonGetter = _default_get,
    api_key_override: str | None = None,
    ssm_client: object | None = None,
    budget_seconds: float = 22.0,
) -> dict[str, dict]:
    """Bounded worker fetch: query Rajasthan once, slice districts, and query missing within budget."""
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    api_key = _resolve_api_key(api_key_override, ssm_client=ssm_client)
    if not api_key:
        return {"ALL": _missing_key_payload(None, checked_at)}

    started = time.monotonic()
    bundle: dict[str, dict] = {}
    state_records: list[dict] = []

    try:
        q_state = urllib.parse.urlencode(
            {
                "api-key": api_key,
                "format": "json",
                "limit": "200",
                "filters[state]": "Rajasthan",
            }
        )
        http_status, body = getter(f"{DATA_GOV_ENDPOINT}?{q_state}", UPSTREAM_TIMEOUT_SECONDS)
        if http_status >= 400:
            raise urllib.error.HTTPError(
                DATA_GOV_ENDPOINT, http_status, f"HTTP {http_status}", hdrs=None, fp=None
            )
        state_records = parse_agmarknet_records(json.loads(body).get("records", []))
        if state_records:
            bundle["ALL"] = _build_success_payload(
                records=state_records,
                scope="rajasthan_wide",
                requested_district=None,
                http_status=http_status,
                checked_at=checked_at,
            )
        else:
            bundle["ALL"] = {
                "commodity": "Mustard",
                "source_name": "AGMARKNET (data.gov.in)",
                "official_url": AGMARKNET_PORTAL_URL,
                "status": "no_matching_records",
                "reason_code": "no_matching_records",
                "api_key_configured": True,
                "scope": "unavailable",
                "requested_district": None,
                "http_status": http_status,
                "checked_at_utc": checked_at,
                "prices_retrieved": False,
                "records": [],
                "highest_comparable": None,
                "message_en": "No dated AGMARKNET crop records matched right now.",
                "message_hi": "अभी कोई ताज़ा AGMARKNET फसल भाव नहीं मिला।",
            }
    except Exception as exc:
        is_to = isinstance(exc, (TimeoutError, socket.timeout)) or "timed out" in str(exc).lower()
        bundle["ALL"] = {
            "commodity": "Mustard",
            "source_name": "AGMARKNET (data.gov.in)",
            "official_url": AGMARKNET_PORTAL_URL,
            "status": "upstream_timeout" if is_to else "upstream_error",
            "reason_code": "upstream_timeout" if is_to else "upstream_error",
            "api_key_configured": True,
            "scope": "unavailable",
            "requested_district": None,
            "http_status": getattr(exc, "code", None),
            "checked_at_utc": checked_at,
            "prices_retrieved": False,
            "records": [],
            "highest_comparable": None,
            "message_en": "AGMARKNET request timed out." if is_to else "Unable to reach AGMARKNET feed.",
            "message_hi": "AGMARKNET अनुरोध का समय समाप्त हो गया।" if is_to else "AGMARKNET से संपर्क नहीं हो सका।",
        }
        return bundle

    for dist in districts:
        clean_dist = dist.strip()
        if not clean_dist:
            continue
        matched_in_state = [
            r for r in state_records if r["district"].strip().lower() == clean_dist.lower()
        ]
        if matched_in_state:
            bundle[clean_dist] = _build_success_payload(
                records=matched_in_state,
                scope="district",
                requested_district=clean_dist,
                http_status=200,
                checked_at=checked_at,
            )
            continue

        if (time.monotonic() - started) >= budget_seconds:
            if state_records:
                bundle[clean_dist] = _build_success_payload(
                    records=state_records,
                    scope="rajasthan_wide",
                    requested_district=clean_dist,
                    http_status=200,
                    checked_at=checked_at,
                )
            continue

        try:
            q_dist = urllib.parse.urlencode(
                {
                    "api-key": api_key,
                    "format": "json",
                    "limit": "100",
                    "filters[state]": "Rajasthan",
                    "filters[district]": clean_dist,
                }
            )
            d_status, d_body = getter(f"{DATA_GOV_ENDPOINT}?{q_dist}", 6)
            if d_status == 200:
                d_recs = parse_agmarknet_records(json.loads(d_body).get("records", []))
                if d_recs:
                    bundle[clean_dist] = _build_success_payload(
                        records=d_recs,
                        scope="district",
                        requested_district=clean_dist,
                        http_status=d_status,
                        checked_at=checked_at,
                    )
                    continue
        except Exception:
            pass

        if state_records:
            bundle[clean_dist] = _build_success_payload(
                records=state_records,
                scope="rajasthan_wide",
                requested_district=clean_dist,
                http_status=200,
                checked_at=checked_at,
            )

    return bundle
