"""Production-shaped G5 restore contract, executable only in a marked Q2P sandbox.

No Windows registry, process, or production filesystem write API is imported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import uuid

import g7_residual

Q2 = Path(__file__).resolve().parents[1]
BASE = Q2 / "fixtures" / "generated"
MARKER = ".q2p-synthetic-root"
VIRTUAL_LOCAL = r"C:\Users\Q2P-Synthetic\AppData\Local"
VIRTUAL_HOME = r"C:\Users\Q2P-Synthetic"
ROOTS = {
    "installation": VIRTUAL_LOCAL + r"\Finish Alert Unified",
    "chrome-extension": VIRTUAL_LOCAL + r"\FinishAlertDesktop\chrome-extension",
    "codex": VIRTUAL_HOME + r"\.codex",
    "state": VIRTUAL_LOCAL + r"\FinishAlertUnified",
    "baseline": VIRTUAL_LOCAL + r"\FinishAlertUnified\G5-Stable\RC3-20261125-183327",
    "bridge": VIRTUAL_LOCAL + r"\FinishAlertUnified\bridge\v1.2.1",
}
COUNTS = {"installation": 13, "chrome-extension": 21, "codex": 1, "state": 2, "baseline": 1, "bridge": 3}
FIXED = {"codex": {"hooks.json"}, "state": {"release-state.json", "install-location.txt"},
         "baseline": {"G5-integrated-baseline.json"},
         "bridge": {"finish-alert-bridge.exe", "com.corsenne.finish_alert.json", "bridge-config.json"}}
FIELDS = (("nativeMessagingHost", "(Default)", "nativeManifest"),
          ("run", "FinishAlertUnified", "autorun"),
          ("uninstall", "DisplayName", "displayName"),
          ("uninstall", "DisplayVersion", "displayVersion"),
          ("uninstall", "InstallLocation", "installLocation"),
          ("uninstall", "UninstallString", "uninstallString"))
UNINSTALL_KEY = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Finish Alert Unified"


class RestoreError(Exception):
    pass


def fail(code):
    raise RestoreError(code)


def reparse(path):
    if path.is_symlink():
        return True
    if os.name == "nt" and path.exists():
        return bool(path.stat(follow_symlinks=False).st_file_attributes & 0x400)
    return False


def no_reparse(path):
    for item in (path, *path.parents):
        if reparse(item):
            fail("REPARSE_POINT_REJECTED")


def relative_parts(value):
    if (not isinstance(value, str) or not value or value.startswith(("/", "\\"))
            or ":" in value or any(ord(c) < 32 for c in value)):
        fail("INVALID_PATH")
    parts = re.split(r"[\\/]", value)
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts):
        fail("INVALID_PATH")
    return parts


def child(base, value):
    path = base.joinpath(*relative_parts(value))
    no_reparse(path)
    if not path.resolve().is_relative_to(base.resolve()):
        fail("PATH_ESCAPE")
    return path


def safe_root(root):
    root = Path(root)
    if not root.is_absolute() or not root.name.startswith("q2p-case-"):
        fail("ROOT_OUTSIDE_SYNTHETIC_BASE")
    no_reparse(root)
    if root.parent.resolve() != BASE.resolve():
        fail("ROOT_OUTSIDE_SYNTHETIC_BASE")
    marker = child(root, MARKER)
    if not marker.is_file() or marker.read_text(encoding="utf-8") != "Q2P_SYNTHETIC_ONLY\n":
        fail("SYNTHETIC_MARKER_INVALID")
    return root


def load(path):
    no_reparse(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        fail("INVALID_INPUT")
    if not isinstance(value, dict):
        fail("INVALID_INPUT")
    return value


def digest(path):
    no_reparse(path)
    if not path.is_file():
        fail("BACKUP_MISSING")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def winpath(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]:[\\/][^\x00-\x1f]*", value):
        fail("INVALID_SOURCE")
    parts = re.split(r"[\\/]", value[3:])
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts):
        fail("INVALID_SOURCE")
    return value[:2].casefold() + "\\" + "\\".join(parts).casefold()


def target(root, category, subpath):
    if category not in COUNTS:
        fail("DESTINATION_NOT_ALLOWED")
    parts = relative_parts(subpath)
    if category in FIXED and "\\".join(parts).casefold() not in {x.casefold() for x in FIXED[category]}:
        fail("DESTINATION_NOT_ALLOWED")
    # Installation and Chrome names are machine-specific in the real manifest.
    # Preflight permits them by category, count, path containment and source equality.
    virtual = ROOTS[category] + "\\" + "\\".join(parts)
    destination = child(root, "destinations/" + category + "/" + "/".join(parts))
    return virtual, destination


def registry_adapter(snapshot, store):
    key = snapshot.get("uninstallKey")
    if not isinstance(key, str):
        fail("UNEXPECTED_UNINSTALL_KEY")
    key = key.strip().replace("/", "\\")
    key = re.sub(r"^HKEY_CURRENT_USER\\", lambda _: "HKCU:\\", key, flags=re.I)
    key = re.sub(r"^HKCU\\", lambda _: "HKCU:\\", key, flags=re.I)
    if key.casefold() != UNINSTALL_KEY.casefold():
        fail("UNEXPECTED_UNINSTALL_KEY")
    if not isinstance(snapshot.get("uninstall"), dict):
        fail("REGISTRY_SNAPSHOT_INVALID")
    updates = {}
    for section, name, field in FIELDS:
        value = snapshot["uninstall"].get(field) if section == "uninstall" else snapshot.get(field)
        if not isinstance(value, str) or not value or "\x00" in value or len(value) > 4096:
            fail("REGISTRY_SNAPSHOT_INVALID")
        if not isinstance(store.get(section), dict):
            fail("REGISTRY_STORE_INVALID")
        updates[(section, name)] = value
    if updates[("uninstall", "DisplayVersion")] != "1.2.1":
        fail("REGISTRY_SNAPSHOT_INVALID")
    if winpath(updates[("nativeMessagingHost", "(Default)")]) != winpath(ROOTS["bridge"] + r"\com.corsenne.finish_alert.json"):
        fail("NATIVE_MANIFEST_PATH_MISMATCH")
    if winpath(updates[("uninstall", "InstallLocation")]) != winpath(ROOTS["installation"]):
        fail("INSTALL_LOCATION_MISMATCH")
    for section, name in (("run", "FinishAlertUnified"), ("uninstall", "UninstallString")):
        value = updates[(section, name)]
        if ROOTS["installation"].casefold() not in value.casefold() or any(x in value for x in ("\n", "\r", "&", "|")):
            fail("REGISTRY_VALUE_OUT_OF_SCOPE")
    return updates


def prepare(root):
    root = safe_root(root)
    main = load(child(root, "backup/backup-manifest.json"))
    bridge = load(child(root, "backup/g5-bridge-backup-record.json"))
    snapshot = load(child(root, "backup/registry-snapshot.json"))
    store = load(child(root, "registry-store.json"))
    if main.get("gate") != "G7-3C-4" or main.get("sourceVersion") != "1.2.1" or not isinstance(main.get("files"), list) or len(main["files"]) != 38:
        fail("MAIN_BACKUP_CONTRACT_FAIL")
    if bridge.get("gate") != "G7-3C-7" or not isinstance(bridge.get("files"), list) or len(bridge["files"]) != 3:
        fail("BRIDGE_BACKUP_CONTRACT_FAIL")
    seen, counts, entries = set(), dict.fromkeys(COUNTS, 0), []
    for record in main["files"]:
        if not isinstance(record, dict):
            fail("BACKUP_RECORD_INVALID")
        parts = relative_parts(record.get("relative"))
        if len(parts) < 2 or parts[0] == "bridge":
            fail("DESTINATION_NOT_ALLOWED")
        category, subpath = parts[0], "/".join(parts[1:])
        virtual, dest = target(root, category, subpath)
        if winpath(record.get("source")) != winpath(virtual):
            fail("DESTINATION_SOURCE_FIELD_MISMATCH")
        source = child(root, "backup/main/" + "/".join(parts))
        _entry(record, category, source, dest, seen, counts, entries)
    for record in bridge["files"]:
        if not isinstance(record, dict):
            fail("BACKUP_RECORD_INVALID")
        name = record.get("name")
        relative_parts(name)
        if name.casefold() not in {x.casefold() for x in FIXED["bridge"]}:
            fail("DESTINATION_NOT_ALLOWED")
        _, dest = target(root, "bridge", name)
        source = child(root, "backup/bridge/" + name)
        _entry(record, "bridge", source, dest, seen, counts, entries)
    if counts != COUNTS:
        fail("CATEGORY_COUNTS_FAIL")
    updates = registry_adapter(snapshot, store)
    state = load(child(root, "process-state.json"))
    if state.get("g5Running") is not False or state.get("g7Running") is not False:
        fail("PROCESS_RUNNING_OR_UNKNOWN")
    residual = residual_plan(root, main, entries, updates, store)
    return {"entries": entries, "updates": updates, "store": store, "residual": residual}


def residual_plan(root, main, entries, updates, store):
    audit_path = child(root, "backup/g7-install-manifest.json")
    fixed_path = child(root, "backup/g7-only-approved.json")
    if not audit_path.exists() and not fixed_path.exists():
        return None  # R01 fixture: the 54 original tests retain their contract.
    if not audit_path.is_file() or not fixed_path.is_file():
        fail("RESIDUAL_AUDIT_INCOMPLETE")
    audit, approved = load(audit_path), load(fixed_path)
    if audit.get("gate") != "Q2P-R5-G7-AUDIT" or approved.get("gate") != "Q2P-R5-FROZEN-15":
        fail("RESIDUAL_AUDIT_INVALID")
    g5 = [{"name": "/".join(relative_parts(r["relative"])[1:]), "sha256": r["sha256"]}
          for r in main["files"] if relative_parts(r["relative"])[0] == "installation"]
    diff = g7_residual.difference(g5, audit.get("files"), fail)
    if approved.get("files") != diff["g7Only"]:
        fail("RESIDUAL_FIXED_LIST_MISMATCH")
    real_audit_path = child(root, "backup/real-g7-only-audit.json")
    if real_audit_path.exists() and g7_residual.real_approved(load(real_audit_path), fail) != approved["files"]:
        fail("REAL_AUDIT_APPROVAL_MISMATCH")
    installation = child(root, "destinations/installation")
    allowed = {r["name"].casefold() for r in g5 + audit["files"]}
    if installation.exists():
        for p in installation.rglob("*"):
            no_reparse(p)
            if p.is_file() and p.relative_to(installation).as_posix().casefold() not in allowed:
                fail("UNKNOWN_INSTALLATION_FILE")
    removals = [(child(installation, r["name"]), r["sha256"]) for r in diff["g7Only"]]
    present = [p.exists() for p, _ in removals]
    if any(present) and not all(present):
        fail("PARTIAL_RESIDUAL_STATE")
    if all(present):
        for p, expected in removals:
            if not p.is_file() or digest(p) != expected:
                fail("RESIDUAL_SHA256_MISMATCH")
        for item in diff["same"] + diff["changed"]:
            p = child(installation, item["name"])
            if not p.is_file() or digest(p) != item["sha256"]:
                fail("G7_INSTALL_SHA256_MISMATCH")
        return {"entries": removals, "alreadyClean": False, "diff": diff}
    # A repeated run is allowed only after a complete G5 restoration.
    if any(not dest.is_file() or digest(dest) != expected for _, dest, expected in entries):
        fail("PARTIAL_RESIDUAL_STATE")
    if any(store[section].get(name) != value for (section, name), value in updates.items()):
        fail("PARTIAL_RESIDUAL_STATE")
    return {"entries": removals, "alreadyClean": True, "diff": diff}


def _entry(record, category, source, dest, seen, counts, entries):
    key = str(dest).casefold()
    if key in seen:
        fail("DUPLICATE_DESTINATION")
    seen.add(key)
    expected = record.get("sha256")
    if not isinstance(expected, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
        fail("INVALID_EXPECTED_HASH")
    if digest(source) != expected.casefold():
        fail("BACKUP_SHA256_MISMATCH")
    counts[category] += 1
    entries.append((source, dest, expected.casefold()))


def atomic(path, data):
    no_reparse(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".q2p-" + uuid.uuid4().hex)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def record(root, folder, value):
    path = child(root, folder + "/" + uuid.uuid4().hex + ".json")
    atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())
    return path


def run(root, mode, environment="Synthetic", fault=None):
    if environment != "Synthetic":
        fail("Q2P_PRODUCTION_EXECUTION_BLOCKED")
    if mode not in ("Inspect", "Plan", "Rehearse", "Restore"):
        fail("INVALID_MODE")
    root = safe_root(root)
    if mode == "Restore":
        lock = child(root, ".q2p-lock")
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            fail("CONCURRENT_RESTORE")
    else:
        lock = None
    try:
        if mode == "Restore" and child(root, "journal/active.json").exists():
            fail("INTERRUPTED_RESTORE")
        if mode == "Restore" and any(p.name.startswith(".q2p-residual-") for p in (root / "destinations").rglob("*")):
            fail("UNKNOWN_RESIDUAL")
        plan = prepare(root)
        if mode in ("Inspect", "Plan"):
            return {"status": "PASS", "mode": mode, "files": 41, "registryValues": 6,
                    "g7Only": len(plan["residual"]["entries"]) if plan["residual"] else 0,
                    "changes": [str(x[1].relative_to(root)) for x in plan["entries"]] if mode == "Plan" else None,
                    "remove": [str(x[0].relative_to(root)) for x in plan["residual"]["entries"]]
                    if mode == "Plan" and plan["residual"] and not plan["residual"]["alreadyClean"] else []}
        if mode == "Rehearse":
            for source, dest, expected in plan["entries"]:
                rehearsal = child(root, "rehearsal/" + str(dest.relative_to(root)))
                atomic(rehearsal, source.read_bytes())
                if digest(rehearsal) != expected:
                    fail("REHEARSAL_SHA256_MISMATCH")
            return {"status": "PASS", "mode": mode, "filesVerified": 41}
        return execute(root, plan, fault)
    finally:
        if lock is not None:
            lock.unlink(missing_ok=True)


def execute(root, plan, fault):
    store_path = child(root, "registry-store.json")
    if any(dest.exists() and not dest.is_file() for _, dest, _ in plan["entries"]):
        fail("FILE_CONFLICT")
    before = [(dest, dest.read_bytes() if dest.exists() else None) for _, dest, _ in plan["entries"]]
    residual = plan["residual"]
    removed_before = [(p, p.read_bytes() if p.exists() else None) for p, _ in residual["entries"]] if residual else []
    old_store = store_path.read_bytes()
    needed = (sum(len(data or b"") for _, data in before + removed_before)
              + sum(source.stat().st_size for source, _, _ in plan["entries"]))
    if fault == "space" or shutil.disk_usage(root).free < needed:
        fail("INSUFFICIENT_SPACE")
    if fault in ("permission", "lock"):
        fail("PERMISSION_DENIED" if fault == "permission" else "FILE_LOCKED")
    receipt = {"status": "FAIL", "mode": "Restore", "filesVerified": 0, "registryValuesVerified": 0,
               "residualRemoved": 0, "residualVerifiedAbsent": 0,
               "rollback": "NOT_NEEDED", "error": None}
    active = child(root, "journal/active.json")
    record(root, "journal", {"event": "PREVALIDATED", "files": 41, "registryValues": 6,
                              "g7Only": len(removed_before)})
    atomic(active, b'{"state":"WRITING"}\n')
    changed = False
    try:
        if residual and not residual["alreadyClean"]:
            for index, (path, expected) in enumerate(residual["entries"]):
                no_reparse(path)
                if digest(path) != expected:
                    fail("RESIDUAL_SHA256_MISMATCH")
                path.unlink()
                changed = True
                receipt["residualRemoved"] += 1
                if fault in ("residual_copy", "residual_rollback") and index == 4:
                    fail("INJECTED_RESIDUAL_FAILURE")
            record(root, "journal", {"event": "RESIDUAL_REMOVED", "count": 15})
        for index, (source, dest, _) in enumerate(plan["entries"]):
            no_reparse(source)
            no_reparse(dest)
            if source.stat().st_size and digest(source) != plan["entries"][index][2]:
                fail("BACKUP_CHANGED_DURING_RESTORE")
            atomic(dest, source.read_bytes())
            changed = True
            if fault in ("copy", "rollback") and index == 9:
                fail("INJECTED_COPY_FAILURE")
        updated = json.loads(old_store)
        for index, ((section, name), value) in enumerate(plan["updates"].items()):
            updated[section][name] = value
            atomic(store_path, (json.dumps(updated, indent=2) + "\n").encode())
            if fault == "registry" and index == 2:
                fail("INJECTED_REGISTRY_FAILURE")
        for _, dest, expected in plan["entries"]:
            if digest(dest) != expected:
                fail("POST_RESTORE_SHA256_MISMATCH")
            receipt["filesVerified"] += 1
        actual = load(store_path)
        for (section, name), value in plan["updates"].items():
            if actual[section].get(name) != value:
                fail("POST_RESTORE_REGISTRY_MISMATCH")
            receipt["registryValuesVerified"] += 1
        if residual:
            for path, _ in residual["entries"]:
                no_reparse(path)
                if path.exists():
                    fail("RESIDUAL_REMAINING")
                receipt["residualVerifiedAbsent"] += 1
        receipt["status"] = "PASS"
    except Exception as exc:
        receipt["error"] = str(exc)
        errors = []
        if changed:
            for index, (dest, data) in enumerate(reversed(before)):
                try:
                    if fault == "rollback" and index == 0:
                        raise PermissionError("injected rollback failure")
                    if data is None:
                        dest.unlink(missing_ok=True)
                    else:
                        atomic(dest, data)
                except OSError as rollback_error:
                    errors.append(f"file:{rollback_error.__class__.__name__}")
            try:
                atomic(store_path, old_store)
            except OSError as rollback_error:
                errors.append(f"registry:{rollback_error.__class__.__name__}")
            for index, (path, data) in enumerate(removed_before):
                if data is not None:
                    try:
                        if fault == "residual_rollback" and index == 0:
                            raise PermissionError("injected residual rollback failure")
                        atomic(path, data)
                    except OSError as rollback_error:
                        errors.append(f"residual:{rollback_error.__class__.__name__}")
            receipt["rollback"] = "PARTIAL_FAILURE" if errors else "PASS"
            if errors:
                receipt["rollbackErrors"] = errors
        record(root, "journal", {"event": "FAILED", "error": receipt["error"], "rollback": receipt["rollback"],
                                 "residualRemoved": receipt["residualRemoved"]})
    else:
        record(root, "journal", {"event": "VERIFIED", "files": 41, "registryValues": 6,
                                 "residualAbsent": receipt["residualVerifiedAbsent"]})
    record(root, "receipts", receipt)
    if receipt["rollback"] != "PARTIAL_FAILURE":
        active.unlink(missing_ok=True)
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", choices=("Synthetic", "Production"), required=True)
    parser.add_argument("--mode", choices=("Inspect", "Plan", "Rehearse", "Restore", "Simulate"), required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    try:
        if args.root is None:
            fail("ROOT_REQUIRED")
        result = run(args.root, args.mode, args.environment)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["status"] == "PASS" else 1
    except RestoreError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
