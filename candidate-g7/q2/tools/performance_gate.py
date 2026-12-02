"""Evaluate six read-only phase measurements against provisional release limits."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import performance_probe as probe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    records = {}
    for phase in probe.PHASES:
        path = args.directory / (phase + ".json")
        if path.is_file():
            try:
                records[phase] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
    result = probe.evaluate(records)
    print(json.dumps(result))
    return {"PASS": 0, "FAIL": 1, "HOLD": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
