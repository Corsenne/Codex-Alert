"""One-shot isolated restore using verified copies; always remove the private fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil

import audit_real_package as audit_tool
import generate_production_fixture as fixture
import g7_residual
import production_restore_engine as engine


def rehearse(base, pinned):
    paths = audit_tool.paths(base)
    fresh = audit_tool.audit(*paths)
    if fresh != pinned:
        engine.fail("PINNED_REAL_AUDIT_MISMATCH")
    installer, extracted, backup, bridge_backup, bridge_record, _ = paths
    root = fixture.generate()
    try:
        # Remove only placeholder files created inside this marked, newly generated fixture.
        for folder in (root / "backup/main", root / "backup/bridge", root / "destinations/installation"):
            for item in folder.rglob("*"):
                if item.is_file():
                    item.unlink()
        main = audit_tool.read_json(backup / "backup-manifest.json")
        bridge = audit_tool.read_json(bridge_record)
        records = []
        for record in main["files"]:
            parts = record["relative"].replace("\\", "/").split("/")
            category, name = parts[0], "/".join(parts[1:])
            data = backup.joinpath(*parts).read_bytes()
            source = engine.child(root, "backup/main/" + "/".join(parts))
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(data)
            destination = engine.child(root, "destinations/" + "/".join(parts))
            destination.parent.mkdir(parents=True, exist_ok=True)
            if category != "installation":
                destination.write_bytes(b"synthetic current state\n")
            records.append({"relative": "/".join(parts), "source": engine.ROOTS[category] + "\\" + name.replace("/", "\\"),
                            "sha256": record["sha256"]})
        fixture.write_json(root / "backup/backup-manifest.json", {"gate": "G7-3C-4", "sourceVersion": "1.2.1", "files": records})
        for record in bridge["files"]:
            name = record["name"]
            (root / "backup/bridge" / name).write_bytes((bridge_backup / name).read_bytes())
        fixture.write_json(root / "backup/g5-bridge-backup-record.json", bridge)
        g7 = []
        for source in extracted.rglob("*"):
            if not source.is_file() or source.relative_to(extracted).parts[0] == "$PLUGINSDIR":
                continue
            name = source.relative_to(extracted).as_posix()
            destination = engine.child(root, "destinations/installation/" + name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(source.read_bytes())
            g7.append({"name": name, "sha256": audit_tool.sha256(source)})
        fixture.write_json(root / "backup/g7-install-manifest.json", {"gate": "Q2P-R5-G7-AUDIT", "files": g7})
        approved = g7_residual.real_approved(pinned, engine.fail)
        fixture.write_json(root / "backup/g7-only-approved.json", {"gate": "Q2P-R5-FROZEN-15", "files": approved})
        fixture.write_json(root / "backup/real-g7-only-audit.json", pinned)
        result = engine.run(root, "Restore")
        if (result["status"], result["residualRemoved"], result["filesVerified"],
                result["registryValuesVerified"], result["residualVerifiedAbsent"]) != ("PASS", 15, 41, 6, 15):
            engine.fail("AUDITED_REHEARSAL_FAILED")
        # Detect any change to the immutable original inputs during rehearsal.
        if audit_tool.audit(*paths) != pinned:
            engine.fail("SOURCE_CHANGED_DURING_REHEARSAL")
        return {"status": "PASS", "g7OnlyRemoved": 15, "g5FilesVerified": 41,
                "registryValuesVerified": 6, "g7OnlyVerifiedAbsent": 15,
                "originalInputsUnchanged": True, "fixtureRemoved": True}
    finally:
        engine.safe_root(root)
        if root.parent.resolve() != engine.BASE.resolve():
            engine.fail("FIXTURE_CLEANUP_SCOPE_HOLD")
        shutil.rmtree(root)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=Path.home() / "AppData" / "Local" / "CodexAlertDev" / "G7-Integration")
    parser.add_argument("--audit", type=Path, default=engine.Q2 / "fixtures" / "real-g7-only-audit.json")
    args = parser.parse_args()
    try:
        print(json.dumps(rehearse(args.base, audit_tool.read_json(args.audit))))
        return 0
    except (engine.RestoreError, audit_tool.AuditError, OSError, ValueError) as exc:
        print(f"AUDITED_REHEARSAL_HOLD:{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
