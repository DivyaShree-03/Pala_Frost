"""Cloud AGMARKNET (data.gov.in) proxy helper with secret-free diagnostics and zero fabrication."""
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

HttpJsonGetter = Callable[[str, int], tuple[int, str]]


def _default_get(url: str, timeout: int = UPSTREAM_TIMEOUT_SECONDS) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-CloudMarket/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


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


def fetch_market_prices(
    *,
    district: str | None = None,
    getter: HttpJsonGetter = _default_get,
    api_key_override: str | None = None,
) -> dict:
    clean_district = (district or "").strip() or None
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    api_key = (
        api_key_override if api_key_override is not None else os.getenv("DATA_GOV_IN_API_KEY", "")
    ).strip()

    if not api_key:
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
            top, comparable = _select_top_crops(records)
            return {
                "commodity": "Mustard",
                "source_name": "AGMARKNET (data.gov.in)",
                "official_url": AGMARKNET_PORTAL_URL,
                "status": "live_records_available",
                "reason_code": "ok",
                "api_key_configured": True,
                "scope": scope,
                "requested_district": clean_district,
                "http_status": http_status,
                "checked_at_utc": checked_at,
                "prices_retrieved": True,
                "records": top,
                "highest_comparable": comparable,
                "message_en": (
                    f"Showing verified AGMARKNET records for {clean_district}."
                    if scope == "district" and clean_district
                    else "Showing Rajasthan-wide verified AGMARKNET mandi prices."
                ),
                "message_hi": (
                    f"{clean_district} के सत्यापित AGMARKNET मंडी भाव।"
                    if scope == "district" and clean_district
                    else "पूरे राजस्थान के सत्यापित AGMARKNET मंडी भाव।"
                ),
            }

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
