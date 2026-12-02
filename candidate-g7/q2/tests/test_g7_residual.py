from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import generate_production_fixture as fixture
import production_restore_engine as engine


class ResidualTests(unittest.TestCase):
    def setUp(self):
        self.root = fixture.generate(with_g7=True)

    def tearDown(self):
        shutil.rmtree(self.root)

    def read(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def write(self, name, value):
        fixture.write_json(self.root / name, value)

    def state(self):
        return ({str(p.relative_to(self.root / "destinations")): p.read_bytes()
                 for p in (self.root / "destinations").rglob("*") if p.is_file()},
                (self.root / "registry-store.json").read_bytes())

    def test_01_exact_difference(self):
        diff = engine.prepare(self.root)["residual"]["diff"]
        self.assertEqual((len(diff["same"]), len(diff["changed"]), len(diff["g7Only"])), (7, 6, 15))
        self.assertEqual(diff["g7Only"], self.read("backup/g7-only-approved.json")["files"])

    def test_02_plan_read_only(self):
        before = self.state()
        result = engine.run(self.root, "Plan")
        self.assertEqual((result["g7Only"], len(result["remove"])), (15, 15))
        self.assertEqual(self.state(), before)

    def test_03_cleanup_restore_registry(self):
        result = engine.run(self.root, "Restore")
        self.assertEqual((result["status"], result["residualRemoved"], result["residualVerifiedAbsent"],
                          result["filesVerified"], result["registryValuesVerified"]),
                         ("PASS", 15, 15, 41, 6))
        self.assertFalse(any((self.root / "destinations/installation" / r["name"]).exists()
                             for r in self.read("backup/g7-only-approved.json")["files"]))

    def test_04_receipt_journal(self):
        result = engine.run(self.root, "Restore")
        receipt = self.read("receipts/" + next((self.root / "receipts").iterdir()).name)
        self.assertEqual(receipt["residualRemoved"], result["residualRemoved"])
        events = [json.loads(p.read_text())["event"] for p in (self.root / "journal").glob("*.json")]
        self.assertIn("RESIDUAL_REMOVED", events)
        self.assertIn("VERIFIED", events)

    def test_05_hash_mismatch_holds(self):
        name = self.read("backup/g7-only-approved.json")["files"][0]["name"]
        (self.root / "destinations/installation" / name).write_text("tampered")
        before = self.state()
        with self.assertRaisesRegex(engine.RestoreError, "RESIDUAL_SHA256_MISMATCH"):
            engine.run(self.root, "Restore")
        self.assertEqual(self.state(), before)

    def test_06_unknown_file_holds(self):
        (self.root / "destinations/installation/unknown.bin").write_text("keep")
        before = self.state()
        with self.assertRaisesRegex(engine.RestoreError, "UNKNOWN_INSTALLATION_FILE"):
            engine.run(self.root, "Restore")
        self.assertEqual(self.state(), before)

    def test_07_fixed_list_mismatch(self):
        data = self.read("backup/g7-only-approved.json")
        data["files"][0]["sha256"] = "0" * 64
        self.write("backup/g7-only-approved.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "RESIDUAL_FIXED_LIST_MISMATCH"):
            engine.run(self.root, "Restore")

    def test_08_copy_failure_compensates_removal(self):
        before = self.state()
        result = engine.run(self.root, "Restore", fault="copy")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assertEqual(self.state(), before)

    def test_09_removal_failure_compensates(self):
        before = self.state()
        result = engine.run(self.root, "Restore", fault="residual_copy")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assertEqual(self.state(), before)

    def test_10_partial_compensation_recorded(self):
        result = engine.run(self.root, "Restore", fault="residual_rollback")
        self.assertEqual(result["rollback"], "PARTIAL_FAILURE")
        self.assertTrue((self.root / "journal/active.json").exists())

    def test_11_repeat_safe(self):
        self.assertEqual(engine.run(self.root, "Restore")["status"], "PASS")
        before = self.state()
        second = engine.run(self.root, "Restore")
        self.assertEqual((second["status"], second["residualRemoved"]), ("PASS", 0))
        self.assertEqual(self.state(), before)

    def test_12_partial_residual_state_holds(self):
        name = self.read("backup/g7-only-approved.json")["files"][0]["name"]
        (self.root / "destinations/installation" / name).unlink()
        with self.assertRaisesRegex(engine.RestoreError, "PARTIAL_RESIDUAL_STATE"):
            engine.run(self.root, "Restore")

    def test_13_process_conflict(self):
        self.write("process-state.json", {"g5Running": False, "g7Running": True})
        with self.assertRaisesRegex(engine.RestoreError, "PROCESS_RUNNING_OR_UNKNOWN"):
            engine.run(self.root, "Restore")

    def test_14_file_lock(self):
        with self.assertRaisesRegex(engine.RestoreError, "FILE_LOCKED"):
            engine.run(self.root, "Restore", fault="lock")

    def test_15_production_blocked(self):
        with self.assertRaisesRegex(engine.RestoreError, "PRODUCTION_EXECUTION_BLOCKED"):
            engine.run(self.root, "Restore", "Production")

    def test_16_reparse_holds(self):
        name = self.read("backup/g7-only-approved.json")["files"][0]["name"]
        target = self.root / "destinations/installation" / name
        original = engine.reparse
        with patch.object(engine, "reparse", side_effect=lambda p: p == target or original(p)):
            with self.assertRaisesRegex(engine.RestoreError, "REPARSE_POINT_REJECTED"):
                engine.run(self.root, "Restore")


if __name__ == "__main__":
    unittest.main(verbosity=2)
