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
import generate_synthetic_backup as generator
import restore_engine as engine


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.root = generator.generate()

    def tearDown(self):
        if self.root.exists():
            shutil.rmtree(self.root)

    def read(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def before(self):
        return ({p.relative_to(self.root / "destinations"): p.read_bytes()
                 for p in (self.root / "destinations").rglob("*") if p.is_file()},
                (self.root / "registry-store.json").read_bytes())

    def assert_unchanged(self, before):
        files, store = before
        self.assertEqual(files, {p.relative_to(self.root / "destinations"): p.read_bytes()
                                 for p in (self.root / "destinations").rglob("*") if p.is_file()})
        self.assertEqual(store, (self.root / "registry-store.json").read_bytes())

    def test_01_inspect_and_simulate(self):
        before = self.before()
        self.assertEqual(engine.run_synthetic(self.root, "Inspect")["files"], 41)
        result = engine.run_synthetic(self.root, "Simulate")
        self.assertEqual(result["files"], 41)
        self.assertEqual(len(list(Path(result["rehearsal"]).rglob("*.*"))), 41)
        self.assert_unchanged(before)

    def test_02_restore_41_hashes_and_6_values(self):
        result = engine.run_synthetic(self.root, "Restore")
        self.assertEqual((result["status"], result["filesVerified"], result["registryValuesVerified"]),
                         ("PASS", 41, 6))
        for entry in self.read("backup/manifest.json")["files"]:
            self.assertEqual(engine.sha256(self.root / "destinations" / entry["destination"]), entry["sha256"])
        snapshot = self.read("backup/registry-snapshot.json")
        store = self.read("registry-store.json")
        for section, name in engine.REGISTRY_FIELDS:
            self.assertEqual(store[section][name], snapshot[section][name])
        self.assertEqual((self.root / "destinations/unrelated.txt").read_text(), "keep unrelated")
        self.assertEqual(store["run"]["OtherApp"], "keep run")
        self.assertEqual(store["uninstall"]["Publisher"], "keep publisher")
        self.assertEqual(store["otherKey"]["OtherValue"], "keep other")
        self.assertEqual(json.loads((self.root / "destinations/chrome-extension/manifest.json").read_text())["extensionId"],
                         "synthetic-fixed-extension-id")
        self.assertEqual(self.read("receipts/" + next((self.root / "receipts").iterdir()).name)["status"], "PASS")

    def test_03_repeat_restore_is_safe(self):
        self.assertEqual(engine.run_synthetic(self.root, "Restore")["status"], "PASS")
        before = self.before()
        self.assertEqual(engine.run_synthetic(self.root, "Restore")["status"], "PASS")
        self.assert_unchanged(before)
        self.assertEqual(len(list((self.root / "receipts").glob("*.json"))), 2)

    def test_04_missing_backup(self):
        (self.root / "backup/files/codex/hooks.json").unlink()
        before = self.before()
        with self.assertRaisesRegex(engine.RestoreError, "BACKUP_MISSING"):
            engine.run_synthetic(self.root, "Restore")
        self.assert_unchanged(before)

    def test_05_hash_mismatch(self):
        (self.root / "backup/files/codex/hooks.json").write_text("corrupt")
        with self.assertRaisesRegex(engine.RestoreError, "BACKUP_SHA256_MISMATCH"):
            engine.run_synthetic(self.root, "Restore")

    def test_06_duplicate_destination(self):
        manifest = self.read("backup/manifest.json")
        manifest["files"][1]["destination"] = manifest["files"][0]["destination"]
        self.write("backup/manifest.json", manifest)
        with self.assertRaisesRegex(engine.RestoreError, "DUPLICATE_DESTINATION"):
            engine.run_synthetic(self.root, "Restore")

    def test_07_traversal_and_absolute_path(self):
        for bad in ("../outside", "codex/../hooks.json", "C:/Windows/win.ini", "/outside", "codex\\hooks.json"):
            with self.subTest(bad=bad):
                manifest = self.read("backup/manifest.json")
                manifest["files"][0]["destination"] = bad
                self.write("backup/manifest.json", manifest)
                with self.assertRaisesRegex(engine.RestoreError, "INVALID_PATH"):
                    engine.run_synthetic(self.root, "Restore")
                # Reset from the pristine generator data by restoring the original record.
                manifest["files"][0]["destination"] = sorted(engine.ALLOWED)[0]
                self.write("backup/manifest.json", manifest)

    def test_08_reparse_point(self):
        target = self.root / "destinations/codex/hooks.json"
        real_reparse = engine._reparse
        with patch.object(engine, "_reparse", side_effect=lambda p: p == target or real_reparse(p)):
            with self.assertRaisesRegex(engine.RestoreError, "REPARSE_POINT_REJECTED"):
                engine.run_synthetic(self.root, "Restore")

    def test_09_copy_failure_rolls_back(self):
        before = self.before()
        result = engine.run_synthetic(self.root, "Restore", fault="copy")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assert_unchanged(before)

    def test_10_registry_failure_rolls_back(self):
        before = self.before()
        result = engine.run_synthetic(self.root, "Restore", fault="registry")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PASS"))
        self.assert_unchanged(before)

    def test_11_process_running(self):
        (self.root / "process-state.json").write_text('{"g5Running": false, "g7Running": true}')
        before = self.before()
        with self.assertRaisesRegex(engine.RestoreError, "PROCESS_RUNNING"):
            engine.run_synthetic(self.root, "Restore")
        self.assert_unchanged(before)

    def test_12_permission_denied(self):
        before = self.before()
        result = engine.run_synthetic(self.root, "Restore", fault="permission")
        self.assertEqual((result["status"], result["error"]), ("FAIL", "PERMISSION_DENIED"))
        self.assert_unchanged(before)

    def test_13_production_restore_blocked(self):
        command = [sys.executable, str(TOOLS / "restore_engine.py"), "--environment", "Production", "--mode", "Restore"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("PRODUCTION_RESTORE_HOLD", result.stderr)

    def test_14_root_outside_synthetic_base(self):
        with self.assertRaisesRegex(engine.RestoreError, "ROOT_OUTSIDE_SYNTHETIC_BASE"):
            engine.run_synthetic(Path.home(), "Restore")

    def test_15_unknown_destination(self):
        manifest = self.read("backup/manifest.json")
        manifest["files"][0]["destination"] = "installation/unknown.exe"
        self.write("backup/manifest.json", manifest)
        with self.assertRaisesRegex(engine.RestoreError, "DESTINATION_NOT_ALLOWED"):
            engine.run_synthetic(self.root, "Restore")

    def test_16_partial_rollback_is_recorded(self):
        actual_atomic = engine.atomic_bytes
        calls = 0

        def broken_rollback(path, data):
            nonlocal calls
            calls += 1
            if calls == 11:
                raise PermissionError("synthetic rollback denial")
            return actual_atomic(path, data)

        with patch.object(engine, "atomic_bytes", side_effect=broken_rollback):
            result = engine.run_synthetic(self.root, "Restore", fault="copy")
        self.assertEqual((result["status"], result["rollback"]), ("FAIL", "PARTIAL_FAILURE"))
        self.assertTrue(result["rollbackErrors"])

    def test_17_production_simulate_blocked(self):
        command = [sys.executable, str(TOOLS / "restore_engine.py"), "--environment", "Production", "--mode", "Simulate"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("PRODUCTION_RESTORE_HOLD", result.stderr)

    def test_18_synthetic_base_reparse_rejected(self):
        actual_reparse = engine._reparse
        with patch.object(engine, "_reparse", side_effect=lambda p: p == engine.SAFE_BASE or actual_reparse(p)):
            with self.assertRaisesRegex(engine.RestoreError, "REPARSE_POINT_REJECTED"):
                engine.run_synthetic(self.root, "Restore")

    def test_19_marker_reparse_rejected(self):
        marker = self.root / ".q2-synthetic-root"
        actual_reparse = engine._reparse
        with patch.object(engine, "_reparse", side_effect=lambda p: p == marker or actual_reparse(p)):
            with self.assertRaisesRegex(engine.RestoreError, "REPARSE_POINT_REJECTED"):
                engine.run_synthetic(self.root, "Restore")


if __name__ == "__main__":
    unittest.main(verbosity=2)
