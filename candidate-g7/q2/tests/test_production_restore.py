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


class ProductionRestoreTests(unittest.TestCase):
    def setUp(self):
        self.root = fixture.generate()

    def tearDown(self):
        shutil.rmtree(self.root)

    def read(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def write(self, name, value):
        fixture.write_json(self.root / name, value)

    def before(self):
        return ({str(p.relative_to(self.root / "destinations")): p.read_bytes()
                 for p in (self.root / "destinations").rglob("*") if p.is_file()},
                (self.root / "registry-store.json").read_bytes())

    def assert_before(self, value):
        self.assertEqual(self.before(), value)

    def test_01_schema_mapping(self):
        plan = engine.prepare(self.root)
        self.assertEqual(len(plan["entries"]), 41)
        self.assertEqual(len(plan["updates"]), 6)

    def test_02_inspect_read_only(self):
        before = self.before()
        self.assertEqual(engine.run(self.root, "Inspect")["files"], 41)
        self.assert_before(before)

    def test_03_plan_read_only(self):
        before = self.before()
        result = engine.run(self.root, "Plan")
        self.assertEqual(len(result["changes"]), 41)
        self.assert_before(before)

    def test_04_rehearse(self):
        before = self.before()
        self.assertEqual(engine.run(self.root, "Rehearse")["filesVerified"], 41)
        self.assert_before(before)

    def test_05_restore_hashes(self):
        result = engine.run(self.root, "Restore")
        self.assertEqual((result["status"], result["filesVerified"]), ("PASS", 41))
        for _, dest, expected in engine.prepare(self.root)["entries"]:
            self.assertEqual(engine.digest(dest), expected)

    def test_06_registry_six_and_unrelated(self):
        self.assertEqual(engine.run(self.root, "Restore")["registryValuesVerified"], 6)
        store = self.read("registry-store.json")
        self.assertEqual(store["run"]["AnotherApp"], "preserve")
        self.assertEqual(store["uninstall"]["Publisher"], "preserve")
        self.assertEqual(store["otherKey"], {"Other": "preserve"})
        self.assertEqual((self.root / "destinations/unrelated.txt").read_text(), "preserve")

    def test_07_repeat_safe(self):
        self.assertEqual(engine.run(self.root, "Restore")["status"], "PASS")
        before = self.before()
        self.assertEqual(engine.run(self.root, "Restore")["status"], "PASS")
        self.assert_before(before)

    def test_08_journal_receipt(self):
        engine.run(self.root, "Restore")
        self.assertEqual(len(list((self.root / "receipts").glob("*.json"))), 1)
        self.assertFalse((self.root / "journal/active.json").exists())
        self.assertIn("VERIFIED", [json.loads(p.read_text())["event"] for p in (self.root / "journal").glob("*.json")])

    def test_09_missing_backup(self):
        (self.root / "backup/main/codex/hooks.json").unlink()
        before = self.before()
        with self.assertRaisesRegex(engine.RestoreError, "BACKUP_MISSING"):
            engine.run(self.root, "Restore")
        self.assert_before(before)

    def test_10_tampered_backup(self):
        (self.root / "backup/main/codex/hooks.json").write_text("tamper")
        with self.assertRaisesRegex(engine.RestoreError, "BACKUP_SHA256_MISMATCH"):
            engine.run(self.root, "Restore")

    def test_11_bad_source(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][0]["source"] = r"C:\Windows\win.ini"
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "DESTINATION_SOURCE_FIELD_MISMATCH"):
            engine.run(self.root, "Plan")

    def test_12_duplicate(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][1] = dict(data["files"][0])
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "DUPLICATE_DESTINATION"):
            engine.run(self.root, "Inspect")

    def test_13_disallowed_target(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][0]["relative"] = "codex/not-hooks.json"
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "DESTINATION_NOT_ALLOWED"):
            engine.run(self.root, "Inspect")

    def test_14_traversal(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][0]["relative"] = "installation/../evil"
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "INVALID_PATH"):
            engine.run(self.root, "Inspect")

    def test_15_unc(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][0]["source"] = r"\\server\share\evil"
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "INVALID_SOURCE"):
            engine.run(self.root, "Inspect")

    def test_16_absolute_relative(self):
        data = self.read("backup/backup-manifest.json")
        data["files"][0]["relative"] = "C:/Windows/file"
        self.write("backup/backup-manifest.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "INVALID_PATH"):
            engine.run(self.root, "Inspect")

    def test_17_reparse(self):
        target = self.root / "backup/main/codex/hooks.json"
        real = engine.reparse
        with patch.object(engine, "reparse", side_effect=lambda p: p == target or real(p)):
            with self.assertRaisesRegex(engine.RestoreError, "REPARSE_POINT_REJECTED"):
                engine.run(self.root, "Inspect")

    def test_18_file_lock(self):
        before = self.before()
        with self.assertRaisesRegex(engine.RestoreError, "FILE_LOCKED"):
            engine.run(self.root, "Restore", fault="lock")
        self.assert_before(before)

    def test_19_permission(self):
        with self.assertRaisesRegex(engine.RestoreError, "PERMISSION_DENIED"):
            engine.run(self.root, "Restore", fault="permission")

    def test_20_space(self):
        with self.assertRaisesRegex(engine.RestoreError, "INSUFFICIENT_SPACE"):
            engine.run(self.root, "Restore", fault="space")

    def test_21_copy_compensation(self):
        before = self.before()
        result = engine.run(self.root, "Restore", fault="copy")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assert_before(before)

    def test_22_registry_compensation(self):
        before = self.before()
        result = engine.run(self.root, "Restore", fault="registry")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assert_before(before)

    def test_23_partial_compensation(self):
        result = engine.run(self.root, "Restore", fault="rollback")
        self.assertEqual(result["rollback"], "PARTIAL_FAILURE")
        self.assertTrue((self.root / "journal/active.json").exists())

    def test_24_multi_run(self):
        (self.root / ".q2p-lock").write_text("held")
        with self.assertRaisesRegex(engine.RestoreError, "CONCURRENT_RESTORE"):
            engine.run(self.root, "Restore")

    def test_25_process_conflict(self):
        self.write("process-state.json", {"g5Running": True, "g7Running": False})
        with self.assertRaisesRegex(engine.RestoreError, "PROCESS_RUNNING_OR_UNKNOWN"):
            engine.run(self.root, "Restore")

    def test_26_process_unknown(self):
        self.write("process-state.json", {"g5Running": False})
        with self.assertRaisesRegex(engine.RestoreError, "PROCESS_RUNNING_OR_UNKNOWN"):
            engine.run(self.root, "Restore")

    def test_27_interrupted(self):
        fixture.write_json(self.root / "journal/active.json", {"state": "WRITING"})
        with self.assertRaisesRegex(engine.RestoreError, "INTERRUPTED_RESTORE"):
            engine.run(self.root, "Restore")

    def test_28_residual(self):
        (self.root / "destinations/.q2p-residual-unknown").write_text("unknown")
        with self.assertRaisesRegex(engine.RestoreError, "UNKNOWN_RESIDUAL"):
            engine.run(self.root, "Restore")

    def test_29_production_restore_blocked(self):
        with self.assertRaisesRegex(engine.RestoreError, "PRODUCTION_EXECUTION_BLOCKED"):
            engine.run(self.root, "Restore", "Production")

    def test_30_production_simulate_blocked(self):
        result = subprocess.run([sys.executable, str(TOOLS / "production_restore_engine.py"),
                                 "--environment", "Production", "--mode", "Simulate", "--root", str(self.root)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("PRODUCTION_EXECUTION_BLOCKED", result.stderr)

    def test_31_registry_key_scope(self):
        data = self.read("backup/registry-snapshot.json")
        data["uninstallKey"] = r"HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Other"
        self.write("backup/registry-snapshot.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "UNEXPECTED_UNINSTALL_KEY"):
            engine.run(self.root, "Inspect")

    def test_32_registry_type(self):
        data = self.read("backup/registry-snapshot.json")
        data["uninstall"]["displayVersion"] = 121
        self.write("backup/registry-snapshot.json", data)
        with self.assertRaisesRegex(engine.RestoreError, "REGISTRY_SNAPSHOT_INVALID"):
            engine.run(self.root, "Inspect")

    def test_33_backup_immutable(self):
        original = {str(p.relative_to(self.root / "backup")): p.read_bytes() for p in (self.root / "backup").rglob("*") if p.is_file()}
        engine.run(self.root, "Restore")
        self.assertEqual(original, {str(p.relative_to(self.root / "backup")): p.read_bytes() for p in (self.root / "backup").rglob("*") if p.is_file()})

    def test_34_file_conflict(self):
        dest = self.root / "destinations/codex/hooks.json"
        dest.unlink()
        dest.mkdir()
        with self.assertRaisesRegex(engine.RestoreError, "FILE_CONFLICT"):
            engine.run(self.root, "Restore")

    def test_35_registry_key_normalization(self):
        data = self.read("backup/registry-snapshot.json")
        data["uninstallKey"] = engine.UNINSTALL_KEY.replace("HKCU:", "HKEY_CURRENT_USER").replace("\\", "/")
        self.write("backup/registry-snapshot.json", data)
        self.assertEqual(engine.run(self.root, "Inspect")["status"], "PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
