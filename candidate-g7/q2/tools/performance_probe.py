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
ATTRIBUTION_VERSION = "g7-owned-webview-branch-v2"
PS_SNAPSHOT = r'''
$ErrorActionPreference = 'Stop'
$processes = @(Get-CimInstance Win32_Process | ForEach-Object {
  @{ ProcessId = $_.ProcessId; ParentProcessId = $_.ParentProcessId;
     Name = $_.Name; ExecutablePath = $_.ExecutablePath;
     CreationUtc = $_.CreationDate.ToUniversalTime().ToString('o');
     CommandLine = $_.CommandLine }
})
$stats = @(Get-Process | ForEach-Object {
  try { $started = $_.StartTime.ToUniversalTime().ToString('o') } catch { $started = $null }
  @{ Id = $_.Id; CPU = $_.CPU; PrivateMemorySize64 = $_.PrivateMemorySize64;
     WorkingSet64 = $_.WorkingSet64; StartUtc = $started }
})
@{ processes = $processes; stats = $stats } | ConvertTo-Json -Depth 5 -Compress
'''
PS_PRECHECK = "$p = @(Get-Process -Name 'finish-alert-desktop' -ErrorAction SilentlyContinue); $p.Count"


class ProbeHold(Exception):
    pass


def parsed_utc(value):
    if not isinstance(value, str):
        raise ProbeHold("PROCESS_CREATION_TIME_UNAVAILABLE")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProbeHold("PROCESS_CREATION_TIME_INVALID") from exc
    if parsed.tzinfo is None:
        raise ProbeHold("PROCESS_CREATION_TIME_INVALID")
    return parsed.astimezone(timezone.utc)


def webview_role(command_line):
    """Classify a verified child without exposing its command line in results."""
    import re
    if not isinstance(command_line, str) or not command_line:
        return "unknown"
    line = command_line
    found = re.search(r"(?:^|\s)--type=([^\s\"]+)", line, flags=re.I)
    kind = found.group(1).casefold() if found else ""
    if kind == "renderer":
        return "renderer"
    if kind == "gpu-process":
        return "gpu"
    if kind == "utility":
        service = re.search(r"(?:^|\s)--utility-sub-type=([^\s\"]+)", line, flags=re.I)
        value = service.group(1).casefold() if service else ""
        return "audio-utility" if "audio" in value else "utility"
    return "browser" if not kind else "other-webview2"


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
    root_created = parsed_utc(by_pid[root].get("CreationUtc"))
    metrics = {int(p["Id"]): p for p in stats}
    if root not in metrics or abs((parsed_utc(metrics[root].get("StartUtc")) - root_created).total_seconds()) > 2:
        raise ProbeHold("G7_PROCESS_IDENTITY_MISMATCH")
    descendants = set()
    rejected = set()
    verified_chains = {}
    for pid, item in by_pid.items():
        if pid == root:
            continue
        cursor, visited, chain = pid, set(), []
        while cursor in by_pid and cursor not in visited and cursor != root:
            visited.add(cursor)
            parent = int(by_pid[cursor].get("ParentProcessId") or 0)
            chain.append((cursor, parent))
            cursor = parent
        if cursor != root:
            continue
        # Check every edge only for processes that otherwise appear to descend from G7.
        if any(parsed_utc(by_pid[child].get("CreationUtc")) < parsed_utc(by_pid[parent].get("CreationUtc"))
               for child, parent in chain):
            rejected.add(pid)
            continue
        descendants.add(pid)
        verified_chains[pid] = chain
    # WebViews behind another application are descendants, but belong to that
    # application's WebView2 environment, not the G7 tray app's own group.
    webviews = {pid for pid, chain in verified_chains.items()
                if all(str(by_pid[child].get("Name", "")).casefold() == "msedgewebview2.exe"
                       for child, _ in chain)}
    external = descendants - webviews
    external_webviews = {pid for pid in external
                         if str(by_pid[pid].get("Name", "")).casefold() == "msedgewebview2.exe"}
    external_roots = {child for pid in external for child, parent in verified_chains[pid]
                      if str(by_pid[child].get("Name", "")).casefold() != "msedgewebview2.exe"
                      and (parent == root or str(by_pid[parent].get("Name", "")).casefold() == "msedgewebview2.exe")}
    group = {root} | webviews
    if not group <= metrics.keys():
        raise ProbeHold("PROCESS_METRICS_INCOMPLETE")
    for pid in group:
        if abs((parsed_utc(metrics[pid].get("StartUtc")) - parsed_utc(by_pid[pid].get("CreationUtc"))).total_seconds()) > 2:
            raise ProbeHold("PROCESS_SNAPSHOT_IDENTITY_MISMATCH")
    roles = {}
    for pid in webviews:
        role = webview_role(by_pid[pid].get("CommandLine"))
        item = roles.setdefault(role, {"count": 0, "privateBytes": 0, "workingSetBytes": 0})
        item["count"] += 1
        item["privateBytes"] += int(metrics[pid].get("PrivateMemorySize64") or 0)
        item["workingSetBytes"] += int(metrics[pid].get("WorkingSet64") or 0)
    return {"g7Pid": root, "g7CreatedUtc": root_created.isoformat(),
            "webviewPids": sorted(webviews), "unexpectedChildPids": sorted(external_roots),
            "externalDescendantCount": len(external),
            "externalWebviewCount": len(external_webviews),
            "externalRootNames": sorted({str(by_pid[pid].get("Name", "unknown")) for pid in external_roots}),
            "rejectedPidReuseCount": len(rejected), "webviewRoles": roles,
            "cpuSeconds": sum(float(metrics[p].get("CPU") or 0) for p in group),
            "privateBytes": sum(int(metrics[p].get("PrivateMemorySize64") or 0) for p in group),
            "workingSetBytes": sum(int(metrics[p].get("WorkingSet64") or 0) for p in group)}


def summarize(samples, phase, logical_cpus=None):
    if len(samples) < 2 or len({(s["g7Pid"], s["g7CreatedUtc"]) for s in samples}) != 1:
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
    result = {"status": "MEASURED", "attributionVersion": ATTRIBUTION_VERSION,
              "phase": phase, "startedUtc": samples[0]["utc"],
              "endedUtc": samples[-1]["utc"], "sampleCount": len(samples), "g7Pid": samples[0]["g7Pid"],
              "g7CreatedUtc": samples[0]["g7CreatedUtc"],
              "cpuPercent": {"average": round(sum(cpu) / len(cpu), 3), "maximum": round(max(cpu), 3)},
              "privateBytes": stats("privateBytes"), "workingSetBytes": stats("workingSetBytes"),
              "webviewChildCount": {"average": round(sum(len(s["webviewPids"]) for s in samples) / len(samples), 2),
                                    "maximum": max(len(s["webviewPids"]) for s in samples)},
              "unexpectedChildCountMaximum": max(len(s["unexpectedChildPids"]) for s in samples),
              "externalDescendantCountMaximum": max(s["externalDescendantCount"] for s in samples),
              "externalWebviewCountMaximum": max(s["externalWebviewCount"] for s in samples),
              "externalRootNames": sorted({name for s in samples for name in s["externalRootNames"]}),
              "rejectedPidReuseCountMaximum": max(s["rejectedPidReuseCount"] for s in samples),
              "webviewRolesAtPeak": max(samples, key=lambda s: s["privateBytes"])["webviewRoles"],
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
    if (baseline.get("status") != "MEASURED" or current.get("status") != "MEASURED"
            or current.get("attributionVersion") != ATTRIBUTION_VERSION
            or current.get("attributionVersion") != baseline.get("attributionVersion")
            or not current.get("g7CreatedUtc") or not baseline.get("g7CreatedUtc")
            or (current.get("g7Pid"), current.get("g7CreatedUtc")) != (baseline.get("g7Pid"), baseline.get("g7CreatedUtc"))):
        raise ProbeHold("PHASE_BASELINE_NOT_COMPARABLE")
    result = {
        "privateAverageDeltaBytes": round(current["privateBytes"]["average"] - baseline["privateBytes"]["average"]),
        "workingSetAverageDeltaBytes": round(current["workingSetBytes"]["average"] - baseline["workingSetBytes"]["average"]),
        "cpuAverageDeltaPercent": round(current["cpuPercent"]["average"] - baseline["cpuPercent"]["average"], 3),
    }
    if peak is not None:
        if (peak.get("status") != "MEASURED" or peak.get("attributionVersion") != current.get("attributionVersion")
                or not peak.get("g7CreatedUtc")
                or (peak.get("g7Pid"), peak.get("g7CreatedUtc")) != (current.get("g7Pid"), current.get("g7CreatedUtc"))):
            raise ProbeHold("PHASE_PEAK_NOT_COMPARABLE")
        result["privateRecoveredFromPeakBytes"] = round(peak["privateBytes"]["maximum"] - current["privateBytes"]["average"])
        result["workingSetRecoveredFromPeakBytes"] = round(peak["workingSetBytes"]["maximum"] - current["workingSetBytes"]["average"])
    return result


def evaluate(records):
    """Provisional release gate; missing or short measurements remain HOLD."""
    if any(phase not in records or records[phase].get("status") != "MEASURED" for phase in PHASES):
        return {"status": "HOLD", "reason": "PHASE_MEASUREMENTS_INCOMPLETE"}
    if any(records[phase].get("attributionVersion") != ATTRIBUTION_VERSION for phase in PHASES):
        return {"status": "HOLD", "reason": "ATTRIBUTION_VERSION_UNVERIFIED"}
    if any(not records[phase].get("g7CreatedUtc") for phase in PHASES):
        return {"status": "HOLD", "reason": "PROCESS_CREATION_TIME_UNAVAILABLE"}
    if len({(records[phase].get("g7Pid"), records[phase].get("g7CreatedUtc")) for phase in PHASES}) != 1:
        return {"status": "HOLD", "reason": "PROCESS_IDENTITY_CHANGED"}
    if any(records[phase].get("externalDescendantCountMaximum", 0) > 0 for phase in PHASES):
        return {"status": "HOLD", "reason": "EXTERNAL_DESCENDANTS_REQUIRE_REVIEW"}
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
        "rolesAttributed": all("unknown" not in records[x].get("webviewRolesAtPeak", {}) for x in PHASES),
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
