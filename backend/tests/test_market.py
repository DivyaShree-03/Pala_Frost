"""Tests for T08 market helper (no invented prices) and offline fallback."""
from __future__ import annotations

import unittest

from app.weather.market import OFFICIAL_AGMARKNET_URL, get_mustard_market_info


class MarketTests(unittest.TestCase):
    def test_market_official_link_and_unreachable_never_invent_prices(self) -> None:
        ok = get_mustard_market_info(checker=lambda _u, _t: 200)
        self.assertEqual(ok.status, "official_link_available")
        self.assertEqual(ok.official_url, OFFICIAL_AGMARKNET_URL)
        self.assertFalse(ok.prices_retrieved)
        self.assertEqual(ok.records, ())

        def fail_probe(_u: str, _t: int) -> int:
            raise OSError("network offline")

        down = get_mustard_market_info(checker=fail_probe)
        self.assertEqual(down.status, "official_link_unreachable")
        self.assertFalse(down.prices_retrieved)
        self.assertEqual(down.records, ())


if __name__ == "__main__":
    unittest.main()
