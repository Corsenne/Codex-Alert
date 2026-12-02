"""Read-only G7 installer/G5 backup audit. Output contains no machine paths or file bytes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import g7_residual

INSTALLER_SHA256 = "372241A45F027654532A45C56A63962618A7DA02A5DECFA5A02CD66C49F215F5"


class AuditError(Exception):
    pass


def require(condition, code):
    if not condition:
        raise AuditError(code)


def safe_file(path):
    for part in (path, *path.parents):
        require(not part.is_symlink(), "REPARSE_POINT_HOLD")
        if sys.platform == "win32" and part.exists():
            require(not bool(part.stat(follow_symlinks=False).st_file_attributes & 0x400), "REPARSE_POINT_HOLD")
    require(path.is_file(), "FILE_MISSING")
    return path


def sha256(path):
    digest = hashlib.sha256()
    with safe_file(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    value = json.loads(safe_file(path).read_text(encoding="utf-8"))
    require(isinstance(value, dict), "INVALID_JSON")
    return value


def audit(installer, extracted, backup, bridge_backup, bridge_record, installed_g5):
    require(sha256(installer).upper() == INSTALLER_SHA256, "INSTALLER_HASH_MISMATCH")
    main = read_json(backup / "backup-manifest.json")
    bridge = read_json(bridge_record)
    require(main.get("gate") == "G7-3C-4" and main.get("sourceVersion") == "1.2.1"
            and isinstance(main.get("files"), list) and len(main["files"]) == 38, "G5_MAIN_CONTRACT_HOLD")
    require(bridge.get("gate") == "G7-3C-7" and isinstance(bridge.get("files"), list)
            and len(bridge["files"]) == 3, "G5_BRIDGE_CONTRACT_HOLD")
    g5_install = []
    for record in main["files"]:
        require(isinstance(record, dict), "G5_RECORD_HOLD")
        parts = str(record.get("relative", "")).replace("\\", "/").split("/")
        require(len(parts) >= 2 and parts[0] in {"installation", "chrome-extension", "codex", "state", "baseline"}
                and all(p not in ("", ".", "..") for p in parts), "G5_RELATIVE_HOLD")
        source = backup.joinpath(*parts)
        require(sha256(source).casefold() == str(record.get("sha256", "")).casefold(), "G5_BACKUP_HASH_HOLD")
        if parts[0] == "installation":
            g5_install.append({"name": "/".join(parts[1:]), "sha256": record["sha256"]})
    require(len(g5_install) == 13, "G5_INSTALL_COUNT_HOLD")
    bridge_names = {"finish-alert-bridge.exe", "com.corsenne.finish_alert.json", "bridge-config.json"}
    require({r.get("name") for r in bridge["files"]} == bridge_names, "BRIDGE_NAMES_HOLD")
    for record in bridge["files"]:
        require(sha256(bridge_backup / record["name"]).casefold() == str(record.get("sha256", "")).casefold(),
                "BRIDGE_BACKUP_HASH_HOLD")
    require(extracted.is_dir(), "EXTRACTED_MISSING")
    g7_install = []
    for path in extracted.rglob("*"):
        if path.is_file():
            relative = path.relative_to(extracted)
            if relative.parts[0] == "$PLUGINSDIR":
                continue  # NSIS temporary plugins are not app installation contents.
            g7_install.append({"name": relative.as_posix(), "sha256": sha256(path)})
    diff = g7_residual.difference(g5_install, g7_install, lambda code: require(False, code))
    g5_names = {r["name"].casefold() for r in g5_install}
    require(installed_g5.is_dir(), "G5_INSTALLED_LOCATION_UNKNOWN_HOLD")
    installed_files = [p for p in installed_g5.rglob("*") if p.is_file()]
    require(len(installed_files) == 13 and {p.relative_to(installed_g5).as_posix().casefold() for p in installed_files} == g5_names,
            "G5_INSTALLED_FILESET_HOLD")
    for record in g5_install:
        require(sha256(installed_g5.joinpath(*record["name"].split("/"))).casefold() == record["sha256"].casefold(),
                "G5_INSTALLED_HASH_HOLD")
    records = []
    for record in diff["g7Only"]:
        name = record["name"]
        path = extracted.joinpath(*name.split("/"))
        g5_side = name.casefold() in g5_names
        installed_present = (installed_g5.joinpath(*name.split("/"))).exists()
        require(not g5_side and installed_present is not True, "G5_SIDE_CONFLICT_HOLD")
        records.append({"installRelative": name, "sha256": record["sha256"], "sizeBytes": safe_file(path).stat().st_size,
                        "g5BackupExists": g5_side, "g5InstalledExists": installed_present,
                        "removalCandidate": True})
    exe_hash = next(r["sha256"] for r in g7_install if r["name"] == "finish-alert-desktop.exe")
    return {"contract": "G7-FINAL-A-R6", "installerSha256": INSTALLER_SHA256.lower(),
            "g7ExeSha256": exe_hash, "g5MainVerified": 38, "bridgeVerified": 3,
            "g5InstallationCount": 13, "g5InstalledVerified": 13, "g7InstallationCount": 28,
            "sameCount": len(diff["same"]), "changedCount": len(diff["changed"]),
            "g7OnlyCount": len(records), "g5OnlyCount": 0, "g7Only": records}


def paths(base):
    candidate = base / "G7-v1.2.2-Candidate-01" / "G7-3P-Release-Candidate-R01"
    g5 = base / "G7-Candidate-01"
    return (candidate / "Finish-Alert-Unified-v1.2.2-NOT-FOR-INSTALL.exe",
            candidate / "R2-Extracted", g5 / "g5-precutover-backup",
            g5 / "g5-bridge-precutover-backup", g5 / "g5-bridge-backup-record.json",
            Path.home() / "AppData" / "Local" / "Finish Alert Unified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=Path.home() / "AppData" / "Local" / "CodexAlertDev" / "G7-Integration")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output_dir = Path(__file__).resolve().parents[1] / "fixtures"
        require(args.output.resolve().parent == output_dir.resolve(), "OUTPUT_OUTSIDE_Q2_FIXTURES")
        for part in (args.output, *args.output.parents):
            require(not part.is_symlink(), "OUTPUT_REPARSE_HOLD")
        result = audit(*paths(args.base))
        # Only the caller-selected output is written; actual source paths remain read-only.
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in result.items() if k != "g7Only"}))
        return 0
    except (AuditError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"FINAL_A_HOLD:{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
