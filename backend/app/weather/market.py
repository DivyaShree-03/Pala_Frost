"""T08 official AGMARKNET mustard market information helper (no invented prices)."""
from __future__ import annotations

import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

OFFICIAL_AGMARKNET_URL = "https://agmarknet.gov.in/"

UrlChecker = Callable[[str, int], int]


@dataclass(frozen=True)
class MarketInfoResponse:
    commodity: str
    source_name: str
    official_url: str
    status: str  # "official_link_available" | "official_link_unreachable"
    http_status: int | None
    checked_at_utc: str
    prices_retrieved: bool
    records: tuple[dict, ...]
    message_en: str
    message_hi: str


def default_url_status(url: str, timeout: int = 8) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": "PalaV2-Market/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return int(resp.status)


def get_mustard_market_info(checker: UrlChecker = default_url_status) -> MarketInfoResponse:
    """Verify official AGMARKNET portal availability; never fabricate mustard prices."""
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        code = checker(OFFICIAL_AGMARKNET_URL, 8)
        reachable = 200 <= code < 400
        return MarketInfoResponse(
            commodity="Mustard (सरसों)",
            source_name="AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
            official_url=OFFICIAL_AGMARKNET_URL,
            status="official_link_available" if reachable else "official_link_unreachable",
            http_status=code,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            message_en=(
                "Live mandi price records are not retrieved automatically without an authorized data feed. "
                "Open the verified official AGMARKNET portal below for dated Rajasthan mustard prices."
            ),
            message_hi=(
                "बिना अधिकृत डेटा फ़ीड के लाइव मंडी भाव स्वतः प्राप्त नहीं किए जा सकते। "
                "ताज़ा सरसों भाव देखने के लिए नीचे दिए गए आधिकारिक AGMARKNET पोर्टल को खोलें।"
            ),
        )
    except Exception:
        return MarketInfoResponse(
            commodity="Mustard (सरसों)",
            source_name="AGMARKNET (Ministry of Agriculture & Farmers Welfare)",
            official_url=OFFICIAL_AGMARKNET_URL,
            status="official_link_unreachable",
            http_status=None,
            checked_at_utc=checked_at,
            prices_retrieved=False,
            records=(),
            message_en=(
                "Official AGMARKNET portal could not be verified right now (offline or unreachable). "
                "No prices are invented; try opening the official link when online."
            ),
            message_hi=(
                "आधिकारिक AGMARKNET पोर्टल अभी सत्यापित नहीं हो सका। कोई नकली भाव नहीं दिखाया गया है; "
                "इंटरनेट होने पर आधिकारिक लिंक खोलें।"
            ),
        )
