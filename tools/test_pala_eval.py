"""Tests of the report machinery only; never product acceptance evidence."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from pala_eval import evaluate, fingerprint, review, comprehension, run_automated, write_report

class EvalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "PROJECT.md").write_text("test project")
        (self.root / "TEST.md").write_text("test table")
        (self.root / "tests").mkdir()
        (self.root / "reports").mkdir()
    def tearDown(self):
        self.tmp.cleanup()
    def test_initial_all_blocked(self):
        report = evaluate(self.root)
        self.assertEqual(report["counts"], {"PASS": 0, "FAIL": 0, "BLOCKED": 9})
        write_report(self.root, report)
        self.assertTrue((self.root / "reports/latest.json").is_file())
    def test_empty_suite_blocked(self):
        (self.root / "tests/test_t02.py").write_text("import unittest\n")
        self.assertEqual(run_automated(self.root, "T02", self.root / "reports")[0], "BLOCKED")
    def test_failed_suite(self):
        (self.root / "tests/test_t02.py").write_text("import unittest\nclass Example(unittest.TestCase):\n def test_bad(self): self.fail('fixture')\n")
        self.assertEqual(run_automated(self.root, "T02", self.root / "reports")[0], "FAIL")
    def test_real_pass_suite(self):
        (self.root / "tests/test_t02.py").write_text("import unittest\nclass Example(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n")
        self.assertEqual(run_automated(self.root, "T02", self.root / "reports")[0], "PASS")
    def test_missing_artifact_or_stale_fingerprint_blocks(self):
        fp = fingerprint(self.root)
        item = {"status": "PASS", "source_fingerprint": fp, "checked_at": datetime.now(timezone.utc).isoformat(), "summary": "Reviewed synthetic fixture", "artifacts": ["evidence.txt"]}
        self.assertEqual(review(self.root, item, fp)[0], "BLOCKED")
        (self.root / "evidence.txt").write_text("fixture")
        self.assertEqual(review(self.root, item, fp)[0], "PASS")
        (self.root / "PROJECT.md").write_text("changed")
        self.assertEqual(review(self.root, item, fingerprint(self.root))[0], "BLOCKED")
    def test_comprehension_threshold_proxy_and_duplicate(self):
        trials = [{"tester_id": str(i), "intended_user": True, "seconds": 25, "risk_correct": True, "action_correct": i != 0, "unassisted": True} for i in range(10)]
        self.assertEqual(comprehension({"trials": trials})[0], "PASS")
        trials[1]["seconds"] = 31
        self.assertEqual(comprehension({"trials": trials})[0], "FAIL")
        trials[1]["intended_user"] = False
        self.assertEqual(comprehension({"trials": trials})[0], "BLOCKED")
        trials[1]["tester_id"] = trials[0]["tester_id"]
        self.assertEqual(comprehension({"trials": trials})[0], "BLOCKED")

if __name__ == "__main__":
    unittest.main()
