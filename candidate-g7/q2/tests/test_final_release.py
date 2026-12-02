from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

Q2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Q2 / "tools"))
import audit_real_package as audit_tool
import g7_residual
import generate_production_fixture as fixture
import performance_probe as perf
import production_restore_engine as engine


class FinalReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = json.loads((Q2 / "fixtures/real-g7-only-audit.json").read_text(encoding="utf-8"))

    def test_01_real_audit_15_complete(self):
        audit = self.audit
        self.assertEqual((audit["g5MainVerified"], audit["bridgeVerified"], audit["g5InstallationCount"], audit["g5InstalledVerified"],
                          audit["g7InstallationCount"], audit["sameCount"], audit["changedCount"],
                          audit["g7OnlyCount"], audit["g5OnlyCount"]), (38, 3, 13, 13, 28, 7, 6, 15, 0))
        self.assertEqual(len(g7_residual.real_approved(audit, engine.fail)), 15)

    def test_02_real_approval_maps_to_r5(self):
        approved = g7_residual.real_approved(self.audit, engine.fail)
        self.assertEqual(approved[0]["name"], self.audit["g7Only"][0]["installRelative"])
        self.assertEqual({r["sha256"] for r in approved}, {r["sha256"] for r in self.audit["g7Only"]})

    def test_03_bad_real_audit_rejected(self):
        data = copy.deepcopy(self.audit)
        data["g7Only"][0]["sizeBytes"] = -1
        with self.assertRaisesRegex(engine.RestoreError, "REAL_AUDIT_INVALID"):
            g7_residual.real_approved(data, engine.fail)

    def test_04_real_audit_mismatch_holds_r5(self):
        root = fixture.generate(with_g7=True)
        try:
            fixture.write_json(root / "backup/real-g7-only-audit.json", self.audit)
            with self.assertRaisesRegex(engine.RestoreError, "REAL_AUDIT_APPROVAL_MISMATCH"):
                engine.run(root, "Restore")
        finally:
            shutil.rmtree(root)

    def test_05_nsis_static_config(self):
        desktop = Q2.parent / "desktop" / "src-tauri"
        config = json.loads((desktop / "tauri.conf.json").read_text(encoding="utf-8"))
        nsis = config["bundle"]["windows"]["nsis"]
        self.assertIn("nsis", config["bundle"]["targets"])
        self.assertEqual(nsis["installMode"], "currentUser")
        self.assertEqual(nsis["installerHooks"], "./windows/release-hooks.nsh")
        self.assertEqual(config["version"], "1.2.2")

    def test_06_nsis_hook_no_auto_integration(self):
        hook = (Q2.parent / "desktop/src-tauri/windows/release-hooks.nsh").read_text(encoding="utf-8")
        self.assertIn("!macro NSIS_HOOK_POSTINSTALL", hook)
        self.assertIn("automatic integration disabled", hook)
        self.assertNotIn("ExecWait", hook)

    def test_07_installer_hash_rejects_wrong_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wrong.exe"
            path.write_bytes(b"synthetic wrong installer")
            with self.assertRaisesRegex(audit_tool.AuditError, "INSTALLER_HASH_MISMATCH"):
                audit_tool.audit(path, Path(folder), Path(folder), Path(folder), path, Path(folder))

    @staticmethod
    def fake_snapshot():
        return {"processes": [
            {"ProcessId": 10, "ParentProcessId": 1, "Name": "finish-alert-desktop.exe", "ExecutablePath": "G7.exe", "CreationUtc": "2026-12-02T00:00:00Z"},
            {"ProcessId": 11, "ParentProcessId": 10, "Name": "msedgewebview2.exe", "ExecutablePath": "web.exe", "CreationUtc": "2026-12-02T00:00:01Z", "CommandLine": "msedgewebview2.exe"},
            {"ProcessId": 12, "ParentProcessId": 11, "Name": "msedgewebview2.exe", "ExecutablePath": "web.exe", "CreationUtc": "2026-12-02T00:00:02Z", "CommandLine": "msedgewebview2.exe --type=renderer"},
            {"ProcessId": 20, "ParentProcessId": 1, "Name": "finish-alert-desktop.exe", "ExecutablePath": "G5.exe", "CreationUtc": "2026-12-02T00:00:00Z"},
            {"ProcessId": 21, "ParentProcessId": 20, "Name": "msedgewebview2.exe", "ExecutablePath": "web.exe", "CreationUtc": "2026-12-02T00:00:01Z"},
        ], "stats": [
            {"Id": 10, "CPU": 2.0, "PrivateMemorySize64": 100, "WorkingSet64": 200, "StartUtc": "2026-12-02T00:00:00Z"},
            {"Id": 11, "CPU": 1.0, "PrivateMemorySize64": 300, "WorkingSet64": 400, "StartUtc": "2026-12-02T00:00:01Z"},
            {"Id": 12, "CPU": 1.0, "PrivateMemorySize64": 500, "WorkingSet64": 600, "StartUtc": "2026-12-02T00:00:02Z"},
            {"Id": 20, "CPU": 9.0, "PrivateMemorySize64": 9000, "WorkingSet64": 9000, "StartUtc": "2026-12-02T00:00:00Z"},
            {"Id": 21, "CPU": 9.0, "PrivateMemorySize64": 9000, "WorkingSet64": 9000, "StartUtc": "2026-12-02T00:00:01Z"},
        ]}

    def test_08_parent_child_group_excludes_g5(self):
        group = perf.select_group(self.fake_snapshot(), "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "g5hash")
        self.assertEqual(group["webviewPids"], [11, 12])
        self.assertEqual((group["privateBytes"], group["workingSetBytes"], group["cpuSeconds"]), (900, 1200, 4.0))
        self.assertEqual(group["webviewRoles"]["browser"]["privateBytes"], 300)
        self.assertEqual(group["webviewRoles"]["renderer"]["privateBytes"], 500)

    def test_09_unverified_process_holds(self):
        with self.assertRaisesRegex(perf.ProbeHold, "G7_PROCESS_NOT_UNIQUELY_VERIFIED"):
            perf.select_group(self.fake_snapshot(), "notg7", lambda p: "other")

    def test_10_summary_records_stats(self):
        first = {"g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00+00:00", "webviewPids": [11], "unexpectedChildPids": [],
                 "externalDescendantCount": 0, "externalWebviewCount": 0, "externalRootNames": [], "rejectedPidReuseCount": 0,
                 "webviewRoles": {"browser": {"count": 1, "privateBytes": 1, "workingSetBytes": 1}}, "cpuSeconds": 1,
                 "privateBytes": 40 * 1024 * 1024, "workingSetBytes": 50 * 1024 * 1024,
                 "monotonic": 1, "utc": "2026-12-02T00:00:00Z"}
        second = {**first, "cpuSeconds": 1.08, "privateBytes": 45 * 1024 * 1024,
                  "workingSetBytes": 55 * 1024 * 1024, "monotonic": 2, "utc": "2026-12-02T00:00:01Z"}
        result = perf.summarize([first, second], "idle", logical_cpus=8)
        self.assertEqual(result["sampleCount"], 2)
        self.assertEqual(result["privateGrowthBytes"], 5 * 1024 * 1024)
        self.assertTrue(result["provisionalTarget"]["memoryWithinLimit"])

    def test_11_unexpected_child_reported(self):
        data = self.fake_snapshot()
        data["processes"].append({"ProcessId": 13, "ParentProcessId": 10, "Name": "other.exe", "ExecutablePath": "other.exe", "CreationUtc": "2026-12-02T00:00:03Z"})
        group = perf.select_group(data, "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "other")
        self.assertEqual(group["unexpectedChildPids"], [13])

    def test_12_phase_delta_and_recovery(self):
        baseline = {"status": "MEASURED", "attributionVersion": perf.ATTRIBUTION_VERSION, "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z", "privateBytes": {"average": 40, "maximum": 45},
                    "workingSetBytes": {"average": 50, "maximum": 55}, "cpuPercent": {"average": 0.2}}
        peak = {"status": "MEASURED", "attributionVersion": perf.ATTRIBUTION_VERSION, "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z", "privateBytes": {"average": 60, "maximum": 80},
                "workingSetBytes": {"average": 70, "maximum": 90}, "cpuPercent": {"average": 1.5}}
        recovery = {"status": "MEASURED", "attributionVersion": perf.ATTRIBUTION_VERSION, "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z", "privateBytes": {"average": 45, "maximum": 50},
                    "workingSetBytes": {"average": 55, "maximum": 60}, "cpuPercent": {"average": 0.3}}
        comparison = perf.compare_phases(recovery, baseline, peak)
        self.assertEqual(comparison["privateAverageDeltaBytes"], 5)
        self.assertEqual(comparison["privateRecoveredFromPeakBytes"], 35)

    def test_13_phase_pid_change_holds(self):
        one = {"status": "MEASURED", "g7Pid": 1, "g7CreatedUtc": "2026-12-02T00:00:00Z"}
        two = {"status": "MEASURED", "g7Pid": 2, "g7CreatedUtc": "2026-12-02T00:00:00Z"}
        with self.assertRaisesRegex(perf.ProbeHold, "PHASE_BASELINE_NOT_COMPARABLE"):
            perf.compare_phases(one, two)

    def test_14_performance_gate_missing_holds(self):
        self.assertEqual(perf.evaluate({})["status"], "HOLD")

    def test_15_performance_gate_complete(self):
        record = {"status": "MEASURED", "attributionVersion": perf.ATTRIBUTION_VERSION,
                  "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z",
                  "startedUtc": "2026-12-02T00:00:00Z", "endedUtc": "2026-12-02T00:11:00Z",
                  "privateBytes": {"average": 50 * 1024 * 1024}, "privateGrowthBytes": 0,
                  "webviewChildCount": {"maximum": 2}, "unexpectedChildCountMaximum": 0, "webviewRolesAtPeak": {"browser": {}},
                  "provisionalTarget": {"memoryWithinLimit": True, "idleCpuUnder1Percent": True}}
        records = {phase: dict(record) for phase in perf.PHASES}
        self.assertEqual(perf.evaluate(records)["status"], "PASS")
        records["idle"] = {**record, "provisionalTarget": {"memoryWithinLimit": False, "idleCpuUnder1Percent": True}}
        self.assertEqual(perf.evaluate(records)["status"], "FAIL")

    def test_16_unverified_g5_location_cannot_approve_removal(self):
        data = copy.deepcopy(self.audit)
        data["g7Only"][0]["g5InstalledExists"] = None
        with self.assertRaisesRegex(engine.RestoreError, "REAL_AUDIT_INVALID"):
            g7_residual.real_approved(data, engine.fail)

    def test_17_reused_parent_pid_excluded(self):
        data = self.fake_snapshot()
        data["processes"][2]["CreationUtc"] = "2026-12-01T23:59:59Z"
        data["stats"][2]["StartUtc"] = "2026-12-01T23:59:59Z"
        group = perf.select_group(data, "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "other")
        self.assertEqual(group["webviewPids"], [11])
        self.assertEqual(group["rejectedPidReuseCount"], 1)

    def test_18_creation_mismatch_holds(self):
        data = self.fake_snapshot()
        data["stats"][1]["StartUtc"] = "2026-12-02T00:01:00Z"
        with self.assertRaisesRegex(perf.ProbeHold, "PROCESS_SNAPSHOT_IDENTITY_MISMATCH"):
            perf.select_group(data, "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "other")

    def test_19_webview_roles(self):
        self.assertEqual(perf.webview_role("msedgewebview2.exe --type=gpu-process"), "gpu")
        self.assertEqual(perf.webview_role("msedgewebview2.exe --type=utility --utility-sub-type=audio.mojom.AudioService"), "audio-utility")
        self.assertEqual(perf.webview_role(None), "unknown")

    def test_20_same_pid_new_start_holds(self):
        old = {"status": "MEASURED", "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z"}
        new = {"status": "MEASURED", "g7Pid": 10, "g7CreatedUtc": "2026-12-02T01:00:00Z"}
        with self.assertRaisesRegex(perf.ProbeHold, "PHASE_BASELINE_NOT_COMPARABLE"):
            perf.compare_phases(new, old)

    def test_21_unrelated_missing_timestamp_ignored(self):
        data = self.fake_snapshot()
        data["processes"].append({"ProcessId": 30, "ParentProcessId": 1, "Name": "ChatGPT.exe"})
        group = perf.select_group(data, "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "other")
        self.assertEqual(group["webviewPids"], [11, 12])

    def test_22_external_app_webview_is_not_g7_memory(self):
        data = self.fake_snapshot()
        data["processes"].extend([
            {"ProcessId": 30, "ParentProcessId": 10, "Name": "ChatGPT.exe", "CreationUtc": "2026-12-02T00:00:03Z"},
            {"ProcessId": 31, "ParentProcessId": 30, "Name": "msedgewebview2.exe", "CreationUtc": "2026-12-02T00:00:04Z", "CommandLine": "msedgewebview2.exe --type=renderer"},
            {"ProcessId": 32, "ParentProcessId": 10, "Name": "Codex.exe", "CreationUtc": "2026-12-02T00:00:03Z"},
            {"ProcessId": 33, "ParentProcessId": 32, "Name": "msedgewebview2.exe", "CreationUtc": "2026-12-02T00:00:04Z", "CommandLine": "msedgewebview2.exe --type=gpu-process"},
        ])
        data["stats"].extend([
            {"Id": 31, "CPU": 5.0, "PrivateMemorySize64": 10000, "WorkingSet64": 10000, "StartUtc": "2026-12-02T00:00:04Z"},
            {"Id": 33, "CPU": 5.0, "PrivateMemorySize64": 10000, "WorkingSet64": 10000, "StartUtc": "2026-12-02T00:00:04Z"},
        ])
        group = perf.select_group(data, "g7hash", lambda p: "g7hash" if p.name == "G7.exe" else "other")
        self.assertEqual(group["webviewPids"], [11, 12])
        self.assertEqual(group["privateBytes"], 900)
        self.assertEqual(group["externalDescendantCount"], 4)
        self.assertEqual(group["externalWebviewCount"], 2)
        self.assertEqual(group["externalRootNames"], ["ChatGPT.exe", "Codex.exe"])

    def test_23_external_descendants_hold_gate_for_review(self):
        record = {"status": "MEASURED", "attributionVersion": perf.ATTRIBUTION_VERSION,
                  "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z",
                  "externalDescendantCountMaximum": 1}
        records = {phase: dict(record) for phase in perf.PHASES}
        self.assertEqual(perf.evaluate(records), {"status": "HOLD", "reason": "EXTERNAL_DESCENDANTS_REQUIRE_REVIEW"})

    def test_24_prior_attribution_cannot_pass_gate(self):
        old = {"status": "MEASURED", "g7Pid": 10, "g7CreatedUtc": "2026-12-02T00:00:00Z"}
        records = {phase: dict(old) for phase in perf.PHASES}
        self.assertEqual(perf.evaluate(records), {"status": "HOLD", "reason": "ATTRIBUTION_VERSION_UNVERIFIED"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
