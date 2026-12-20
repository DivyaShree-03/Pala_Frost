"""Tests for T08 official AGMARKNET (data.gov.in) integration, caching, and fallback."""
from __future__ import annotations

import json
import unittest

from app.weather.market import (
    AGMARKNET_PORTAL_URL,
    clear_market_cache,
    get_mustard_market_info,
    parse_agmarknet_records,
)


class MarketTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_market_cache()

    def tearDown(self) -> None:
        clear_market_cache()

    def test_official_link_and_unreachable_fallback_never_invent_prices(self) -> None:
        ok = get_mustard_market_info(
            getter=lambda _u, _t: (200, "<html></html>"),
            api_key_override="",
        )
        self.assertEqual(ok.status, "official_link_available")
        self.assertEqual(ok.official_url, AGMARKNET_PORTAL_URL)
        self.assertFalse(ok.prices_retrieved)
        self.assertEqual(ok.records, ())

        def fail_probe(_u: str, _t: int) -> tuple[int, str]:
            raise OSError("network offline")

        clear_market_cache()
        down = get_mustard_market_info(getter=fail_probe, api_key_override="")
        self.assertEqual(down.status, "official_link_unreachable")
        self.assertFalse(down.prices_retrieved)
        self.assertEqual(down.records, ())

    def test_parse_agmarknet_records_rejects_incomplete_or_invalid_rows(self) -> None:
        raw = [
            {
                "commodity": "Mustard",
                "market": "Churu",
                "district": "Churu",
                "state": "Rajasthan",
                "variety": "Black",
                "grade": "FAQ",
                "arrival_date": "20/12/2026",
                "modal_price": "5650",
                "min_price": "5500",
                "max_price": "5750",
            },
            # Missing modal_price
            {"commodity": "Wheat", "market": "Churu", "arrival_date": "20/12/2026", "modal_price": ""},
            # Non-positive modal_price
            {"commodity": "Gram", "market": "Churu", "arrival_date": "20/12/2026", "modal_price": "-10"},
            # Invalid date
            {"commodity": "Barley", "market": "Churu", "arrival_date": "not-a-date", "modal_price": "2200"},
            # Missing mandi
            {"commodity": "Bajra", "market": "", "arrival_date": "20/12/2026", "modal_price": "2400"},
        ]
        parsed = parse_agmarknet_records(raw)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].crop, "Mustard")
        self.assertEqual(parsed[0].modal_price, 5650.0)
        self.assertEqual(parsed[0].unit, "INR/Quintal")

    def test_district_priority_ten_crop_cap_comparable_and_secret_safety(self) -> None:
        records = [
            # Two comparable Mustard markets matching crop/variety/grade/date/unit
            {
                "commodity": "Mustard",
                "market": "Sardarshahar",
                "district": "Churu",
                "state": "Rajasthan",
                "variety": "Black",
                "grade": "FAQ",
                "arrival_date": "20/12/2026",
                "modal_price": "5825",
            },
            {
                "commodity": "Mustard",
                "market": "Churu",
                "district": "Churu",
                "state": "Rajasthan",
                "variety": "Black",
                "grade": "FAQ",
                "arrival_date": "20/12/2026",
                "modal_price": "5650",
            },
        ]
        for idx in range(12):
            records.append(
                {
                    "commodity": f"Crop{idx}",
                    "market": "Churu",
                    "district": "Churu",
                    "state": "Rajasthan",
                    "variety": "Other",
                    "grade": "FAQ",
                    "arrival_date": "20/12/2026",
                    "modal_price": str(3000 + idx),
                }
            )

        calls: list[str] = []

        def fake_getter(url: str, _t: int) -> tuple[int, str]:
            calls.append(url)
            return 200, json.dumps({"records": records})

        secret = "SUPER_SECRET_AGMARKNET_TOKEN_XYZ"
        res = get_mustard_market_info(
            district="Churu",
            getter=fake_getter,
            api_key_override=secret,
        )
        self.assertEqual(res.status, "live_records_available")
        self.assertEqual(res.scope, "district")
        self.assertTrue(res.prices_retrieved)
        self.assertEqual(len(res.records), 10)
        self.assertEqual(res.records[0].crop, "Mustard")
        self.assertTrue(res.records[0].is_highest_comparable)
        self.assertIsNotNone(res.highest_comparable)
        assert res.highest_comparable is not None
        self.assertEqual(res.highest_comparable.mandi, "Sardarshahar")
        self.assertEqual(res.highest_comparable.modal_price, 5825.0)
        self.assertEqual(res.highest_comparable.compared_markets_count, 2)
        self.assertNotIn(secret, repr(res))

        # Cached second call should not hit fake_getter again
        res_cached = get_mustard_market_info(
            district="Churu",
            getter=fake_getter,
            api_key_override=secret,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(res_cached.records[0].modal_price, 5825.0)

    def test_rajasthan_wide_fallback_and_retry_and_secret_not_leaked_on_error(self) -> None:
        attempts = {"n": 0}
        state_payload = {
            "records": [
                {
                    "commodity": "Wheat",
                    "market": "Jaipur (F&V)",
                    "district": "Jaipur",
                    "state": "Rajasthan",
                    "variety": "Dara",
                    "grade": "FAQ",
                    "arrival_date": "20/12/2026",
                    "modal_price": "2650",
                }
            ]
        }

        def fallback_getter(url: str, _t: int) -> tuple[int, str]:
            attempts["n"] += 1
            if "filters%5Bdistrict%5D=Nagaur" in url:
                # Simulate empty district feed
                return 200, json.dumps({"records": []})
            if attempts["n"] == 2:
                raise OSError("transient timeout")
            return 200, json.dumps(state_payload)

        res = get_mustard_market_info(
            district="Nagaur",
            getter=fallback_getter,
            api_key_override="TEST_KEY",
        )
        self.assertEqual(res.status, "live_records_available")
        self.assertEqual(res.scope, "rajasthan_wide")
        self.assertEqual(res.requested_district, "Nagaur")
        self.assertIn("Rajasthan-wide", res.message_en)
        self.assertIsNone(res.highest_comparable)
        self.assertEqual(attempts["n"], 3)

        # Ensure API key never leaks even if upstream fails and portal probe succeeds
        clear_market_cache()
        secret = "DO_NOT_LEAK_KEY_999"

        def fail_api_ok_portal(url: str, _t: int) -> tuple[int, str]:
            if "api.data.gov.in" in url:
                raise RuntimeError(f"boom {url}")
            return 200, "ok"

        err_res = get_mustard_market_info(
            district="Churu",
            getter=fail_api_ok_portal,
            api_key_override=secret,
        )
        self.assertEqual(err_res.status, "official_link_available")
        self.assertFalse(err_res.prices_retrieved)
        self.assertNotIn(secret, repr(err_res))


if __name__ == "__main__":
    unittest.main()
