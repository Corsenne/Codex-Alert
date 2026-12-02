"""Read-only G7 process-group sampler. It never starts or stimulates the app."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from audit_real_package import AuditError, read_json, sha256

PHASES = ("idle", "notification", "anna", "leo", "recovery", "repeated")
PS_SNAPSHOT = r'''
$ErrorActionPreference = 'Stop'
$processes = @(Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath)
$stats = @(Get-Process | Select-Object Id,CPU,PrivateMemorySize64,WorkingSet64)
@{ processes = $processes; stats = $stats } | ConvertTo-Json -Depth 5 -Compress
'''
PS_PRECHECK = "$p = @(Get-Process -Name 'finish-alert-desktop' -ErrorAction SilentlyContinue); $p.Count"


class ProbeHold(Exception):
    pass


def snapshot():
    result = subprocess.run(["powershell", "-NoProfile", "-Command", PS_SNAPSHOT],
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise ProbeHold("PROCESS_PARENT_DATA_UNAVAILABLE")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ProbeHold("PROCESS_SNAPSHOT_INVALID") from exc


def select_group(data, expected_exe_hash, hasher=sha256):
    processes = data.get("processes")
    stats = data.get("stats")
    if not isinstance(processes, list) or not isinstance(stats, list):
        raise ProbeHold("PROCESS_SNAPSHOT_INVALID")
    by_pid = {int(p["ProcessId"]): p for p in processes}
    candidates = []
    for pid, item in by_pid.items():
        if str(item.get("Name", "")).casefold() != "finish-alert-desktop.exe":
            continue
        path = item.get("ExecutablePath")
        if path:
            try:
                if hasher(Path(path)).casefold() == expected_exe_hash.casefold():
                    candidates.append(pid)
            except (OSError, AuditError):
                pass
    if len(candidates) != 1:
        raise ProbeHold("G7_PROCESS_NOT_UNIQUELY_VERIFIED")
    root = candidates[0]
    descendants = set()
    for pid, item in by_pid.items():
        if pid == root:
            continue
        cursor, visited = pid, set()
        while cursor in by_pid and cursor not in visited:
            visited.add(cursor)
            cursor = int(by_pid[cursor].get("ParentProcessId") or 0)
            if cursor == root:
                descendants.add(pid)
                break
    webviews = {pid for pid in descendants if str(by_pid[pid].get("Name", "")).casefold() == "msedgewebview2.exe"}
    unexpected = descendants - webviews
    metrics = {int(p["Id"]): p for p in stats}
    group = {root} | webviews
    if not group <= metrics.keys():
        raise ProbeHold("PROCESS_METRICS_INCOMPLETE")
    return {"g7Pid": root, "webviewPids": sorted(webviews), "unexpectedChildPids": sorted(unexpected),
            "cpuSeconds": sum(float(metrics[p].get("CPU") or 0) for p in group),
            "privateBytes": sum(int(metrics[p].get("PrivateMemorySize64") or 0) for p in group),
            "workingSetBytes": sum(int(metrics[p].get("WorkingSet64") or 0) for p in group)}


def summarize(samples, phase, logical_cpus=None):
    if len(samples) < 2 or len({s["g7Pid"] for s in samples}) != 1:
        raise ProbeHold("INSUFFICIENT_STABLE_SAMPLES")
    logical_cpus = logical_cpus or os.cpu_count() or 1
    cpu = []
    for previous, current in zip(samples, samples[1:]):
        elapsed = current["monotonic"] - previous["monotonic"]
        if elapsed <= 0 or current["cpuSeconds"] < previous["cpuSeconds"]:
            raise ProbeHold("PROCESS_COUNTER_RESET")
        cpu.append(100 * (current["cpuSeconds"] - previous["cpuSeconds"]) / elapsed / logical_cpus)
    def stats(key):
        values = [s[key] for s in samples]
        return {"average": round(sum(values) / len(values), 2), "maximum": max(values)}
    result = {"status": "MEASURED", "phase": phase, "startedUtc": samples[0]["utc"],
              "endedUtc": samples[-1]["utc"], "sampleCount": len(samples), "g7Pid": samples[0]["g7Pid"],
              "cpuPercent": {"average": round(sum(cpu) / len(cpu), 3), "maximum": round(max(cpu), 3)},
              "privateBytes": stats("privateBytes"), "workingSetBytes": stats("workingSetBytes"),
              "webviewChildCount": {"average": round(sum(len(s["webviewPids"]) for s in samples) / len(samples), 2),
                                    "maximum": max(len(s["webviewPids"]) for s in samples)},
              "unexpectedChildCountMaximum": max(len(s["unexpectedChildPids"]) for s in samples),
              "privateGrowthBytes": samples[-1]["privateBytes"] - samples[0]["privateBytes"]}
    memory_limit = 100 if phase == "idle" else 150
    result["provisionalTarget"] = {
        "memoryLimitMB": memory_limit,
        "memoryWithinLimit": max(result["privateBytes"]["maximum"], result["workingSetBytes"]["maximum"]) <= memory_limit * 1024 * 1024,
        "idleCpuUnder1Percent": result["cpuPercent"]["average"] < 1 if phase == "idle" else None,
        "noUnexpectedChildren": result["unexpectedChildCountMaximum"] == 0,
    }
    return result


def measure(phase, count, interval, expected_hash):
    precheck = subprocess.run(["powershell", "-NoProfile", "-Command", PS_PRECHECK],
                              capture_output=True, text=True, timeout=15)
    if precheck.returncode or not precheck.stdout.strip().isdigit():
        raise ProbeHold("PROCESS_LIST_UNAVAILABLE")
    if int(precheck.stdout.strip()) == 0:
        raise ProbeHold("APP_PROCESS_NOT_RUNNING")
    samples = []
    for index in range(count):
        group = select_group(snapshot(), expected_hash)
        samples.append({**group, "monotonic": time.monotonic(), "utc": datetime.now(timezone.utc).isoformat()})
        if index + 1 < count:
            time.sleep(interval)
    return summarize(samples, phase)


def compare_phases(current, baseline, peak=None):
    if baseline.get("status") != "MEASURED" or current.get("status") != "MEASURED" or current.get("g7Pid") != baseline.get("g7Pid"):
        raise ProbeHold("PHASE_BASELINE_NOT_COMPARABLE")
    result = {
        "privateAverageDeltaBytes": round(current["privateBytes"]["average"] - baseline["privateBytes"]["average"]),
        "workingSetAverageDeltaBytes": round(current["workingSetBytes"]["average"] - baseline["workingSetBytes"]["average"]),
        "cpuAverageDeltaPercent": round(current["cpuPercent"]["average"] - baseline["cpuPercent"]["average"], 3),
    }
    if peak is not None:
        if peak.get("status") != "MEASURED" or peak.get("g7Pid") != current.get("g7Pid"):
            raise ProbeHold("PHASE_PEAK_NOT_COMPARABLE")
        result["privateRecoveredFromPeakBytes"] = round(peak["privateBytes"]["maximum"] - current["privateBytes"]["average"])
        result["workingSetRecoveredFromPeakBytes"] = round(peak["workingSetBytes"]["maximum"] - current["workingSetBytes"]["average"])
    return result


def evaluate(records):
    """Provisional release gate; missing or short measurements remain HOLD."""
    if any(phase not in records or records[phase].get("status") != "MEASURED" for phase in PHASES):
        return {"status": "HOLD", "reason": "PHASE_MEASUREMENTS_INCOMPLETE"}
    if len({records[phase].get("g7Pid") for phase in PHASES}) != 1:
        return {"status": "HOLD", "reason": "PROCESS_ID_CHANGED"}
    repeated = records["repeated"]
    try:
        start = datetime.fromisoformat(repeated["startedUtc"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(repeated["endedUtc"].replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return {"status": "HOLD", "reason": "REPEATED_DURATION_UNKNOWN"}
    if (end - start).total_seconds() < 600:
        return {"status": "HOLD", "reason": "LONG_DURATION_NOT_MEASURED"}
    baseline, notification, recovery = (records[x] for x in ("idle", "notification", "recovery"))
    checks = {
        "idleMemory100MB": baseline["provisionalTarget"]["memoryWithinLimit"],
        "idleCpuUnder1Percent": baseline["provisionalTarget"]["idleCpuUnder1Percent"],
        "notificationMemory150MB": notification["provisionalTarget"]["memoryWithinLimit"],
        "annaMemory150MB": records["anna"]["provisionalTarget"]["memoryWithinLimit"],
        "leoMemory150MB": records["leo"]["provisionalTarget"]["memoryWithinLimit"],
        "recoveryWithin10MB": recovery["privateBytes"]["average"] <= baseline["privateBytes"]["average"] + 10 * 1024 * 1024,
        "repeatedGrowthWithin10MB": repeated["privateGrowthBytes"] <= 10 * 1024 * 1024,
        "noUnexpectedChildren": all(records[x]["unexpectedChildCountMaximum"] == 0 for x in PHASES),
        "noWebviewProliferation": repeated["webviewChildCount"]["maximum"] <= baseline["webviewChildCount"]["maximum"] + 1,
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks,
            "durationSeconds": (end - start).total_seconds()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=PHASES, required=True)
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--audit", type=Path, default=Path(__file__).resolve().parents[1] / "fixtures/real-g7-only-audit.json")
    parser.add_argument("--baseline", type=Path, help="prior idle measurement JSON for phase delta")
    parser.add_argument("--peak", type=Path, help="prior notification measurement JSON for recovery")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 2 <= args.samples <= 300 or not 0.2 <= args.interval <= 60:
        parser.error("samples must be 2..300 and interval 0.2..60 seconds")
    try:
        expected = read_json(args.audit)["g7ExeSha256"]
        result = measure(args.phase, args.samples, args.interval, expected)
        if args.baseline:
            result["phaseComparison"] = compare_phases(result, read_json(args.baseline),
                                                         read_json(args.peak) if args.peak else None)
    except (ProbeHold, AuditError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        result = {"status": "HOLD", "phase": args.phase, "reason": str(exc),
                  "measuredUtc": datetime.now(timezone.utc).isoformat(), "sampleCount": 0}
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    return 0 if result["status"] == "MEASURED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
