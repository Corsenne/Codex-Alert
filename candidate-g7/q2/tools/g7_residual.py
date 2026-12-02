"""Audited G7-only difference and synthetic residual validation.

The checked-in repository has no actual 15-name audit. This module consumes an
explicit frozen name+hash approval generated from two supplied manifests.
"""
from __future__ import annotations

import re


def difference(g5, g7, bad):
    def index(records, count):
        if not isinstance(records, list) or len(records) != count:
            bad("RESIDUAL_MANIFEST_COUNT")
        result = {}
        for item in records:
            if not isinstance(item, dict):
                bad("RESIDUAL_MANIFEST_INVALID")
            name, sha = item.get("name"), item.get("sha256")
            if (not isinstance(name, str) or not name or name.startswith(("/", "\\"))
                    or ":" in name or any(p in ("", ".", "..") for p in re.split(r"[\\/]", name))
                    or not isinstance(sha, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", sha)):
                bad("RESIDUAL_MANIFEST_INVALID")
            key = name.replace("/", "\\").casefold()
            if key in result:
                bad("RESIDUAL_DUPLICATE")
            result[key] = {"name": name.replace("\\", "/"), "sha256": sha.lower()}
        return result

    old, new = index(g5, 13), index(g7, 28)
    if set(old) - set(new):
        bad("G5_ONLY_UNEXPECTED")
    same = [new[k] for k in old.keys() & new.keys() if old[k]["sha256"] == new[k]["sha256"]]
    changed = [new[k] for k in old.keys() & new.keys() if old[k]["sha256"] != new[k]["sha256"]]
    only = [new[k] for k in new.keys() - old.keys()]
    if (len(same), len(changed), len(only)) != (7, 6, 15):
        bad("RESIDUAL_DIFF_COUNTS")
    return {"same": sorted(same, key=lambda r: r["name"]),
            "changed": sorted(changed, key=lambda r: r["name"]),
            "g7Only": sorted(only, key=lambda r: r["name"])}


def frozen_only(g5, g7, bad):
    """Create the 15-record fixed list from explicit audit inputs, not filenames alone."""
    return difference(g5, g7, bad)["g7Only"]
