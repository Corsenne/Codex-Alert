"""G7 Q2 isolated G5 restore. No production write path exists in this module."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


Q2 = Path(__file__).resolve().parents[1]
SAFE_BASE = Q2 / "fixtures" / "generated"
CONTRACT = Q2 / "fixtures" / "synthetic-contract.json"
INSTALL = (
    "finish-alert-desktop.exe", "uninstall.exe", "Finish-Alert-Unified.exe",
    "Manage-Release.ps1", "Codex-Stop-to-v12.ps1", "release-version.txt",
    "finish-alert-bridge.exe", "tauri.conf.json", "icon.ico", "icon.png",
    "resources/notification.wav", "resources/config.json", "resources/version.json",
)
CHROME = (
    "manifest.json", "background.js", "content.js", "popup.html", "popup.js",
    "popup.css", "offscreen.html", "offscreen.js", "README.md",
    "assets/icon16.png", "assets/icon48.png", "assets/icon128.png",
    "assets/icon16-unread.png", "assets/icon48-unread.png",
    "assets/icon128-unread.png", "tests/background-desktop.cjs",
    "tests/content-regression.cjs", "assets/chime.wav", "assets/badge.svg",
    "assets/notification.png", "options.html",
)
BRIDGE = ("finish-alert-bridge.exe", "com.corsenne.finish_alert.json", "bridge-config.json")
ALLOWED = frozenset(
    [*("installation/" + x for x in INSTALL), *("chrome-extension/" + x for x in CHROME),
     "codex/hooks.json", "state/release-state.json", "state/install-location.txt",
     "baseline/G5-integrated-baseline.json", *("bridge/" + x for x in BRIDGE)]
)
REGISTRY_FIELDS = (
    ("nativeMessagingHost", "(Default)"), ("run", "FinishAlertUnified"),
    ("uninstall", "DisplayName"), ("uninstall", "DisplayVersion"),
    ("uninstall", "InstallLocation"), ("uninstall", "UninstallString"),
)


class RestoreError(Exception):
    pass


def reject(code: str) -> None:
    raise RestoreError(code)


def read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, ValueError) as exc:
        reject(f"INVALID_INPUT:{path.name}:{exc.__class__.__name__}")
    if not isinstance(value, dict):
        reject(f"INVALID_INPUT:{path.name}")
    return value


def sha256(path: Path) -> str:
    try:
        h = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError as exc:
        reject(f"FILE_READ_FAILED:{path}:{exc.__class__.__name__}")


def _reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    if os.name == "nt" and path.exists():
        return bool(path.stat(follow_symlinks=False).st_file_attributes & 0x400)
    return False


def checked_path(base: Path, relative: str) -> Path:
    if (not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative
            or any(ord(c) < 32 for c in relative) or relative.startswith("/")
            or any(p in ("", ".", "..") for p in relative.split("/"))):
        reject("INVALID_PATH")
    path = base
    for part in relative.split("/"):
        path = path / part
        if _reparse(path):
            reject("REPARSE_POINT_REJECTED")
    if not path.resolve().is_relative_to(base.resolve()):
        reject("PATH_ESCAPE")
    return path


def safe_base() -> Path:
    for path in (Q2, Q2 / "fixtures", SAFE_BASE):
        if _reparse(path):
            reject("REPARSE_POINT_REJECTED")
    if not SAFE_BASE.resolve().is_relative_to(Q2.resolve()):
        reject("SYNTHETIC_BASE_ESCAPE")
    return SAFE_BASE


def safe_root(root: Path) -> Path:
    if not root.is_absolute():
        reject("ROOT_NOT_ABSOLUTE")
    base = safe_base().resolve()
    if _reparse(root):
        reject("REPARSE_POINT_REJECTED")
    try:
        relative = root.relative_to(SAFE_BASE)
    except ValueError:
        reject("ROOT_OUTSIDE_SYNTHETIC_BASE")
    if not relative.parts or any(p in (".", "..") for p in relative.parts):
        reject("ROOT_OUTSIDE_SYNTHETIC_BASE")
    current = SAFE_BASE
    for part in relative.parts:
        current = current / part
        if _reparse(current):
            reject("REPARSE_POINT_REJECTED")
    if not root.resolve().is_relative_to(base):
        reject("ROOT_OUTSIDE_SYNTHETIC_BASE")
    marker = checked_path(root, ".q2-synthetic-root")
    if not marker.is_file():
        reject("SYNTHETIC_MARKER_MISSING")
    if marker.read_text(encoding="utf-8") != "Q2_SYNTHETIC_ONLY\n":
        reject("SYNTHETIC_MARKER_INVALID")
    return root


def _check_registry(snapshot: dict, store: dict) -> None:
    if not isinstance(snapshot, dict) or not isinstance(store, dict):
        reject("REGISTRY_STORE_INVALID")
    for section, name in REGISTRY_FIELDS:
        if not isinstance(snapshot.get(section), dict) or not isinstance(store.get(section), dict):
            reject("REGISTRY_STORE_INVALID")
        if not isinstance(snapshot[section].get(name), str):
            reject("REGISTRY_SNAPSHOT_INVALID")
    if snapshot["uninstall"]["DisplayVersion"] != "1.2.1":
        reject("REGISTRY_SNAPSHOT_INVALID")


def prepare(root: Path) -> dict:
    root = safe_root(root)
    contract = read_json(CONTRACT)
    if (contract.get("expectedMainCount"), contract.get("expectedBridgeCount"),
            contract.get("expectedRegistryValueCount")) != (38, 3, 6):
        reject("CONTRACT_INVALID")
    manifest = read_json(checked_path(root, "backup/manifest.json"))
    snapshot = read_json(checked_path(root, "backup/registry-snapshot.json"))
    store = read_json(checked_path(root, "registry-store.json"))
    if manifest.get("environment") != "Synthetic" or manifest.get("sourceVersion") != "1.2.1":
        reject("BACKUP_CONTRACT_INVALID")
    records = manifest.get("files")
    if not isinstance(records, list) or len(records) != 41:
        reject("BACKUP_COUNT_INVALID")
    seen = set()
    entries = []
    counts = {key: 0 for key in ("installation", "chrome-extension", "codex", "state", "baseline", "bridge")}
    for record in records:
        if not isinstance(record, dict):
            reject("BACKUP_RECORD_INVALID")
        relative = record.get("destination")
        if not isinstance(relative, str):
            reject("INVALID_PATH")
        dest = checked_path(root, "destinations/" + relative)
        key = str(dest).casefold()
        if key in seen:
            reject("DUPLICATE_DESTINATION")
        seen.add(key)
        if relative not in ALLOWED:
            reject("DESTINATION_NOT_ALLOWED")
        source = checked_path(root, "backup/files/" + relative)
        expected = record.get("sha256")
        if not isinstance(expected, str) or len(expected) != 64 or any(c not in "0123456789abcdefABCDEF" for c in expected):
            reject("INVALID_EXPECTED_HASH")
        if not source.is_file():
            reject("BACKUP_MISSING")
        if sha256(source).lower() != expected.lower():
            reject("BACKUP_SHA256_MISMATCH")
        category = relative.split("/", 1)[0]
        counts[category] += 1
        entries.append((source, dest, expected.lower(), relative))
    if set(x[3] for x in entries) != ALLOWED or counts != {
        "installation": 13, "chrome-extension": 21, "codex": 1,
        "state": 2, "baseline": 1, "bridge": 3,
    }:
        reject("DESTINATION_ALLOWLIST_MISMATCH")
    _check_registry(snapshot, store)
    state = read_json(checked_path(root, "process-state.json"))
    if state.get("g5Running") is not False or state.get("g7Running") is not False:
        reject("PROCESS_RUNNING")
    return {"entries": entries, "snapshot": snapshot, "store": store}


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".q2-" + uuid.uuid4().hex)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _receipt(root: Path, receipt: dict) -> None:
    path = checked_path(root, "receipts/" + uuid.uuid4().hex + ".json")
    atomic_bytes(path, (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def run_synthetic(root: Path, mode: str, fault: str | None = None) -> dict:
    root = safe_root(root)
    if mode not in ("Inspect", "Simulate", "Restore"):
        reject("INVALID_MODE")
    plan = prepare(root)
    if mode == "Inspect":
        return {"status": "PASS", "mode": mode, "files": 41, "registryValues": 6}
    if mode == "Simulate":
        rehearsal = checked_path(root, "rehearsal/" + uuid.uuid4().hex)
        for source, _, expected, relative in plan["entries"]:
            target = checked_path(rehearsal, relative)
            atomic_bytes(target, source.read_bytes())
            if sha256(target) != expected:
                reject("REHEARSAL_SHA256_MISMATCH")
        return {"status": "PASS", "mode": mode, "files": 41, "registryValues": 6,
                "rehearsal": str(rehearsal)}
    entries = plan["entries"]
    store_path = checked_path(root, "registry-store.json")
    receipt = {"environment": "Synthetic", "mode": mode, "status": "FAIL", "filesVerified": 0,
               "registryValuesVerified": 0, "rollback": "NOT_NEEDED", "error": None}
    before: list[tuple[Path, bytes | None]] = []
    original_store = store_path.read_bytes()
    changed = False
    try:
        # Save every destination before the first mutation.
        for _, dest, _, _ in entries:
            before.append((dest, dest.read_bytes() if dest.exists() else None))
        if fault == "permission":
            reject("PERMISSION_DENIED")
        for index, (source, dest, _, _) in enumerate(entries):
            atomic_bytes(dest, source.read_bytes())
            changed = True
            if fault == "copy" and index == 9:
                reject("INJECTED_COPY_FAILURE")
        updated = copy.deepcopy(plan["store"])
        for index, (section, name) in enumerate(REGISTRY_FIELDS):
            updated[section][name] = plan["snapshot"][section][name]
            atomic_bytes(store_path, (json.dumps(updated, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            if fault == "registry" and index == 2:
                reject("INJECTED_REGISTRY_FAILURE")
        for _, dest, expected, _ in entries:
            if sha256(dest) != expected:
                reject("POST_RESTORE_SHA256_MISMATCH")
            receipt["filesVerified"] += 1
        actual = read_json(store_path)
        for section, name in REGISTRY_FIELDS:
            if actual[section].get(name) != plan["snapshot"][section][name]:
                reject("POST_RESTORE_REGISTRY_MISMATCH")
            receipt["registryValuesVerified"] += 1
        if receipt["filesVerified"] != 41 or receipt["registryValuesVerified"] != 6:
            reject("POST_RESTORE_COUNT_MISMATCH")
        receipt["status"] = "PASS"
        receipt["rollback"] = "NOT_NEEDED"
    except Exception as exc:
        receipt["error"] = str(exc)
        if changed:
            failures = []
            for dest, data in reversed(before):
                try:
                    if data is None:
                        dest.unlink(missing_ok=True)
                    else:
                        atomic_bytes(dest, data)
                except OSError as rollback_exc:
                    failures.append(f"{dest}:{rollback_exc.__class__.__name__}")
            try:
                atomic_bytes(store_path, original_store)
            except OSError as rollback_exc:
                failures.append(f"registry:{rollback_exc.__class__.__name__}")
            receipt["rollback"] = "PARTIAL_FAILURE" if failures else "PASS"
            if failures:
                receipt["rollbackErrors"] = failures
        else:
            receipt["rollback"] = "NOT_NEEDED"
    _receipt(root, receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", choices=("Synthetic", "Production"), required=True)
    parser.add_argument("--mode", choices=("Inspect", "Simulate", "Restore"), required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    if args.environment == "Production":
        if args.mode != "Inspect":
            print("Q2_PRODUCTION_RESTORE_BLOCKED_PASS: PRODUCTION_RESTORE_HOLD", file=sys.stderr)
            return 2
        script = Q2 / "tools" / "G7-3Q-Q2-Restore-Preflight.ps1"
        return subprocess.call(["powershell", "-NoProfile", "-File", str(script), "-Mode", "Inspect"])
    if args.root is None:
        parser.error("Synthetic requires --root")
    try:
        result = run_synthetic(args.root, args.mode)
    except RestoreError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
