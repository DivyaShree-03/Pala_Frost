"""Tests for T08 official AGMARKNET (data.gov.in) integration, root-cause diagnostics, and fallback."""
from __future__ import annotations

import json
import unittest
import urllib.error
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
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

    def test_missing_api_key_distinguished_without_inventing_prices(self) -> None:
        ok = get_mustard_market_info(
            getter=lambda _u, _t: (200, "<html></html>"),
            api_key_override="",
        )
        self.assertEqual(ok.status, "missing_api_key")
        self.assertEqual(ok.reason_code, "missing_api_key")
        self.assertFalse(ok.api_key_configured)
        self.assertTrue(ok.portal_reachable)
        self.assertEqual(ok.official_url, AGMARKNET_PORTAL_URL)
        self.assertFalse(ok.prices_retrieved)
        self.assertEqual(ok.records, ())

        clear_market_cache()
        down = get_mustard_market_info(
            getter=lambda _u, _t: (_ for _ in ()).throw(OSError("network offline")),
            api_key_override="",
        )
        self.assertEqual(down.status, "missing_api_key")
        self.assertFalse(down.portal_reachable)
        self.assertFalse(down.prices_retrieved)
        self.assertEqual(down.records, ())

    def test_upstream_timeout_and_http_error_and_no_matching_records_distinguished(self) -> None:
        def timeout_getter(_u: str, _t: int) -> tuple[int, str]:
            raise TimeoutError("timed out reading data.gov.in")

        t_res = get_mustard_market_info(
            district="Churu",
            getter=timeout_getter,
            api_key_override="SECRET_KEY_1",
        )
        self.assertEqual(t_res.status, "upstream_timeout")
        self.assertEqual(t_res.reason_code, "upstream_timeout")
        self.assertTrue(t_res.api_key_configured)
        self.assertFalse(t_res.prices_retrieved)
        self.assertNotIn("SECRET_KEY_1", repr(t_res))

        def http_403_getter(url: str, _t: int) -> tuple[int, str]:
            raise urllib.error.HTTPError(url, 403, "Forbidden", hdrs=None, fp=None)

        err_res = get_mustard_market_info(
            district="Bharatpur",
            getter=http_403_getter,
            api_key_override="SECRET_KEY_2",
        )
        self.assertEqual(err_res.status, "upstream_error")
        self.assertEqual(err_res.reason_code, "upstream_http_403")
        self.assertEqual(err_res.http_status, 403)
        self.assertFalse(err_res.prices_retrieved)
        self.assertNotIn("SECRET_KEY_2", repr(err_res))

        empty_res = get_mustard_market_info(
            district="Churu",
            getter=lambda _u, _t: (200, json.dumps({"records": []})),
            api_key_override="TEST_KEY",
        )
        self.assertEqual(empty_res.status, "no_matching_records")
        self.assertEqual(empty_res.reason_code, "no_matching_records")
        self.assertFalse(empty_res.prices_retrieved)

    def test_parse_agmarknet_records_rejects_incomplete_or_invalid_rows(self) -> None:
        raw = [
            {
                "commodity": "Mustard",
                "market": "Bharatpur",
                "district": "Bharatpur",
                "state": "Rajasthan",
                "variety": "Black",
                "grade": "FAQ",
                "arrival_date": "20/12/2026",
                "modal_price": "5650",
            },
            {"commodity": "Wheat", "market": "Churu", "arrival_date": "20/12/2026", "modal_price": ""},
            {"commodity": "Gram", "market": "Churu", "arrival_date": "20/12/2026", "modal_price": "-10"},
            {"commodity": "Barley", "market": "Churu", "arrival_date": "not-a-date", "modal_price": "2200"},
            {"commodity": "Bajra", "market": "", "arrival_date": "20/12/2026", "modal_price": "2400"},
        ]
        parsed = parse_agmarknet_records(raw)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].crop, "Mustard")
        self.assertEqual(parsed[0].modal_price, 5650.0)
        self.assertEqual(parsed[0].unit, "INR/Quintal")

    def test_district_priority_ten_crop_cap_comparable_and_refresh_bypass(self) -> None:
        records = [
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
        self.assertNotIn(secret, repr(res))

        # Cached call uses memory cache; refresh=True forces fresh call
        get_mustard_market_info(district="Churu", getter=fake_getter, api_key_override=secret)
        self.assertEqual(len(calls), 1)
        get_mustard_market_info(
            district="Churu", refresh=True, getter=fake_getter, api_key_override=secret
        )
        self.assertEqual(len(calls), 2)

    def test_bharatpur_non_mustard_and_rajasthan_wide_fallback_and_api_route(self) -> None:
        # Bharatpur returns non-mustard crop directly; Sikar falls back to Rajasthan-wide
        def route_getter(url: str, _t: int) -> tuple[int, str]:
            if "filters%5Bdistrict%5D=Bharatpur" in url:
                return 200, json.dumps(
                    {
                        "records": [
                            {
                                "commodity": "Wheat",
                                "market": "Bharatpur",
                                "district": "Bharatpur",
                                "state": "Rajasthan",
                                "variety": "Dara",
                                "grade": "FAQ",
                                "arrival_date": "20/12/2026",
                                "modal_price": "2610",
                            },
                            {
                                "commodity": "Bajra",
                                "market": "Nadbai",
                                "district": "Bharatpur",
                                "state": "Rajasthan",
                                "variety": "Hybrid",
                                "grade": "FAQ",
                                "arrival_date": "20/12/2026",
                                "modal_price": "2380",
                            },
                        ]
                    }
                )
            if "filters%5Bdistrict%5D=Sikar" in url:
                return 200, json.dumps({"records": []})
            return 200, json.dumps(
                {
                    "records": [
                        {
                            "commodity": "Guar",
                            "market": "Bikaner",
                            "district": "Bikaner",
                            "state": "Rajasthan",
                            "variety": "Local",
                            "grade": "FAQ",
                            "arrival_date": "20/12/2026",
                            "modal_price": "5120",
                        }
                    ]
                }
            )

        bharatpur = get_mustard_market_info(
            district="Bharatpur",
            getter=route_getter,
            api_key_override="KEY_OK",
        )
        self.assertEqual(bharatpur.status, "live_records_available")
        self.assertEqual(bharatpur.scope, "district")
        self.assertEqual([r.crop for r in bharatpur.records], ["Wheat", "Bajra"])

        sikar_fb = get_mustard_market_info(
            district="Sikar",
            getter=route_getter,
            api_key_override="KEY_OK",
        )
        self.assertEqual(sikar_fb.status, "live_records_available")
        self.assertEqual(sikar_fb.scope, "rajasthan_wide")
        self.assertEqual(sikar_fb.records[0].crop, "Guar")

        # Verify FastAPI route forwards district + refresh cleanly
        with patch("app.main.get_mustard_market_info", return_value=bharatpur) as mocked:
            client = TestClient(create_app())
            resp = client.get("/api/market/prices?district=Bharatpur&refresh=true")
            self.assertEqual(resp.status_code, 200)
            mocked.assert_called_once_with(district="Bharatpur", refresh=True)


if __name__ == "__main__":
    unittest.main()
