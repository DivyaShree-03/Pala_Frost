"""Phase 0 backend health endpoint tests."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


class HealthTests(unittest.TestCase):
    def test_health_ok_with_temp_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "test.sqlite3"
            old_val = os.environ.get("PALA_DB_PATH")
            os.environ["PALA_DB_PATH"] = str(db_file)
            try:
                client = TestClient(create_app())
                res = client.get("/health")
                self.assertEqual(res.status_code, 200)
                body = res.json()
                self.assertEqual(body["status"], "ok")
                self.assertEqual(body["service"], "pala-v2-backend")
                self.assertEqual(body["cloud"], "empty")
                self.assertTrue(body["database"]["ok"])
                self.assertEqual(body["database"]["engine"], "sqlite")
                self.assertIsInstance(body["market_api_key_configured"], bool)
                self.assertTrue(db_file.is_file())
            finally:
                if old_val is None:
                    os.environ.pop("PALA_DB_PATH", None)
                else:
                    os.environ["PALA_DB_PATH"] = old_val

    def test_health_degraded_when_sqlite_unusable(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            old_val = os.environ.get("PALA_DB_PATH")
            os.environ["PALA_DB_PATH"] = tmpdir
            try:
                client = TestClient(create_app())
                res = client.get("/health")
                self.assertEqual(res.status_code, 503)
                body = res.json()
                self.assertEqual(body["status"], "degraded")
                self.assertFalse(body["database"]["ok"])
                self.assertTrue(body["database"]["error"])
            finally:
                if old_val is None:
                    os.environ.pop("PALA_DB_PATH", None)
                else:
                    os.environ["PALA_DB_PATH"] = old_val


if __name__ == "__main__":
    unittest.main()
