"""Generate disposable production-shaped records using only invented file contents."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import uuid

import production_restore_engine as engine
import g7_residual


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def generate(with_g7=False):
    engine.BASE.mkdir(parents=True, exist_ok=True)
    root = engine.BASE / ("q2p-case-" + uuid.uuid4().hex)
    root.mkdir()
    (root / engine.MARKER).write_text("Q2P_SYNTHETIC_ONLY\n", encoding="utf-8")
    main = []
    # These are invented fixture names, never a claimed Production file allowlist.
    categories = {
        "installation": [f"fixture-install-{i:02d}.bin" for i in range(13)],
        "chrome-extension": [f"fixture-extension-{i:02d}.bin" for i in range(21)],
        "codex": ["hooks.json"],
        "state": ["release-state.json", "install-location.txt"],
        "baseline": ["G5-integrated-baseline.json"],
    }
    for category, names in categories.items():
        for name in names:
            relative = category + "/" + name
            data = ("Q2P invented backup: " + relative + "\n").encode()
            source = root / "backup/main" / category / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(data)
            destination = root / "destinations" / category / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("invented current state", encoding="utf-8")
            main.append({"source": engine.ROOTS[category] + "\\" + name,
                         "relative": relative, "sha256": hashlib.sha256(data).hexdigest()})
    bridge = []
    for name in sorted(engine.FIXED["bridge"]):
        data = ("Q2P invented bridge: " + name + "\n").encode()
        source = root / "backup/bridge" / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(data)
        destination = root / "destinations/bridge" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("invented current state", encoding="utf-8")
        bridge.append({"name": name, "sha256": hashlib.sha256(data).hexdigest()})
    write_json(root / "backup/backup-manifest.json", {"gate": "G7-3C-4", "sourceVersion": "1.2.1", "files": main})
    write_json(root / "backup/g5-bridge-backup-record.json", {"gate": "G7-3C-7", "files": bridge})
    write_json(root / "backup/registry-snapshot.json", {
        "nativeManifest": engine.ROOTS["bridge"] + r"\com.corsenne.finish_alert.json",
        "autorun": '"' + engine.ROOTS["installation"] + r'\finish-alert-desktop.exe"',
        "uninstallKey": engine.UNINSTALL_KEY,
        "uninstall": {"displayName": "Finish Alert Unified", "displayVersion": "1.2.1",
                      "installLocation": engine.ROOTS["installation"],
                      "uninstallString": '"' + engine.ROOTS["installation"] + r'\uninstall.exe"'},
    })
    write_json(root / "registry-store.json", {
        "nativeMessagingHost": {"(Default)": "invented current", "Other": "preserve"},
        "run": {"FinishAlertUnified": "invented current", "AnotherApp": "preserve"},
        "uninstall": {"DisplayName": "invented current", "DisplayVersion": "1.2.2",
                      "InstallLocation": "invented current", "UninstallString": "invented current",
                      "Publisher": "preserve"}, "otherKey": {"Other": "preserve"},
    })
    write_json(root / "process-state.json", {"g5Running": False, "g7Running": False})
    (root / "destinations/unrelated.txt").write_text("preserve", encoding="utf-8")
    if with_g7:
        g5 = [{"name": record["relative"].split("/", 1)[1], "sha256": record["sha256"]}
              for record in main if record["relative"].startswith("installation/")]
        g7 = []
        for index, record in enumerate(g5):
            name = record["name"]
            dest = root / "destinations/installation" / name
            data = (root / "backup/main/installation" / name).read_bytes() if index < 7 else (
                "Q2P invented changed G7: " + name + "\n").encode()
            dest.write_bytes(data)
            g7.append({"name": name, "sha256": hashlib.sha256(data).hexdigest()})
        for index in range(15):
            name = f"fixture-g7-only-{index:02d}.bin"
            data = ("Q2P invented G7 only: " + name + "\n").encode()
            (root / "destinations/installation" / name).write_bytes(data)
            g7.append({"name": name, "sha256": hashlib.sha256(data).hexdigest()})
        approved = g7_residual.frozen_only(g5, g7, engine.fail)
        write_json(root / "backup/g7-install-manifest.json", {"gate": "Q2P-R5-G7-AUDIT", "files": g7})
        write_json(root / "backup/g7-only-approved.json", {"gate": "Q2P-R5-FROZEN-15", "files": approved})
    return root


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-g7", action="store_true", help="include synthetic R5 G7 audit and residuals")
    args = parser.parse_args()
    print(generate(with_g7=args.with_g7))
