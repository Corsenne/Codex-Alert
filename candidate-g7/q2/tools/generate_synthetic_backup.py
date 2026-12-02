"""Create disposable Q2 data under fixtures/generated, never from real backups."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import uuid

from restore_engine import ALLOWED, SAFE_BASE, checked_path, reject, safe_base


def generate(name: str | None = None) -> Path:
    safe_base()
    name = name or ("case-" + uuid.uuid4().hex)
    if not name.startswith("case-") or not name[5:].replace("-", "").isalnum():
        reject("INVALID_SYNTHETIC_NAME")
    root = SAFE_BASE / name
    if root.exists():
        reject("SYNTHETIC_ROOT_EXISTS")
    root.mkdir(parents=True)
    (root / ".q2-synthetic-root").write_text("Q2_SYNTHETIC_ONLY\n", encoding="utf-8")
    records = []
    for relative in sorted(ALLOWED):
        source = checked_path(root, "backup/files/" + relative)
        source.parent.mkdir(parents=True, exist_ok=True)
        if relative == "chrome-extension/manifest.json":
            payload = (json.dumps({"name": "Synthetic Finish Alert", "version": "1.2.1",
                                  "extensionId": "synthetic-fixed-extension-id"}) + "\n").encode("utf-8")
        else:
            payload = ("synthetic G5 v1.2.1\n" + relative + "\n").encode("utf-8")
        source.write_bytes(payload)
        records.append({"destination": relative, "sha256": hashlib.sha256(payload).hexdigest()})
        dest = checked_path(root, "destinations/" + relative)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("synthetic G7 current: " + relative, encoding="utf-8")
    manifest = {"environment": "Synthetic", "sourceVersion": "1.2.1", "files": records}
    (root / "backup/manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    snapshot = {
        "nativeMessagingHost": {"(Default)": "SYNTHETIC/bridge/com.corsenne.finish_alert.json"},
        "run": {"FinishAlertUnified": "SYNTHETIC/finish-alert-desktop.exe"},
        "uninstall": {
            "DisplayName": "Finish Alert Unified", "DisplayVersion": "1.2.1",
            "InstallLocation": "SYNTHETIC/installation", "UninstallString": "SYNTHETIC/uninstall.exe",
        },
    }
    (root / "backup/registry-snapshot.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    store = {
        "nativeMessagingHost": {"(Default)": "synthetic G7 manifest", "Unrelated": "keep native"},
        "run": {"FinishAlertUnified": "synthetic G7 launch", "OtherApp": "keep run"},
        "uninstall": {
            "DisplayName": "synthetic G7", "DisplayVersion": "1.2.2",
            "InstallLocation": "synthetic G7 location", "UninstallString": "synthetic G7 uninstall",
            "Publisher": "keep publisher",
        },
        "otherKey": {"OtherValue": "keep other"},
    }
    (root / "registry-store.json").write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")
    (root / "process-state.json").write_text('{"g5Running": false, "g7Running": false}\n', encoding="utf-8")
    (root / "destinations/unrelated.txt").write_text("keep unrelated", encoding="utf-8")
    return root


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name")
    args = parser.parse_args()
    print(generate(args.name))
