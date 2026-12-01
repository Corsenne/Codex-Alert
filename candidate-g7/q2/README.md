# G7-3Q-Q2 — G5 recovery preparation

Status: **Inspect and isolated Simulate PASS on the original development PC**. **Production Restore is NOT IMPLEMENTED. G7 production update is HOLD.**

## Tracked files
- `tools/G7-3Q-Q2-Restore-Preflight.ps1`: machine-specific, read-only validation of G5 backup hashes, destination mapping (38 main + 3 Native Bridge), and six registry values; `Simulate` creates an isolated 41-file rehearsal directory. This tool does **not** restore production or install G7.
- `fixtures/synthetic-contract.json`: illustrative metadata and expected counts only; it contains NO actual backups, actual registry values, file hashes, credentials, or installed-machine paths. It is NOT a runnable fixture for the current machine-specific script.

## Confirmed gates
- G7 v1.2.2 candidate: UI/notification acceptance 6/6 PASS (Anna, Leo, tray label, click, notification ordering).
- NSIS package SHA256: `372241A45F027654532A45C56A63962618A7DA02A5DECFA5A02CD66C49F215F5`; package audit PASS (26 resource hashes, expected Tauri UNK -> NSS marker).
- G5 backup: 38 main records + 3 external Native Bridge records hash-verified. Registry snapshot: 6 values verified against original PC. Isolated restore rehearsal: 41/41 PASS.
- Source tree preserved separately in `candidate-g7/desktop` on branch `feature/codex-finish-alert-g0-g2`.

## Restoration contract (12 operations)
1. Validate G5 backup hashes and registry records.
2. Stop only the verified G7 desktop process.
3. Restore G5 installed files including uninstall.exe.
4. Restore G5 external Native Bridge directory.
5. Restore G5 Chrome extension without changing its ID.
6. Restore Codex hooks.json from the pre-cutover backup.
7. Restore release-state.json and install-location.txt.
8. Restore only the dedicated Native Messaging registry value.
9. Restore only FinishAlertUnified autorun value.
10. Restore exact G5 uninstall registration.
11. Verify all restored hashes and registrations.
12. Restart G5 desktop and test ChatGPT and Codex notifications.

## Safety restrictions
- Do not import the entire Windows Run registry export.
- Do not use legacy `Manage-Release Rollback` (it restores pre-G5, not G5).
- Do not run G5 and G7 simultaneously.
- Do not execute the NSIS candidate until a separately tested, production-capable recovery tool is available.
- Do not commit actual `hooks.json`, registry exports/snapshots, backup manifests with user paths, real backup files, generated EXE, installers, private notification audio, logs, or production state.

## On another Windows PC
Clone/pull the branch to continue source code development, then install Node/Rust/Tauri dependencies. The Q2 preflight **cannot run as-is on another PC** because it expects backups and locations from the original PC. Refactor dependency injection, build synthetic test coverage, and validate a production Restore workflow independently before deployment. Never apply another PC's backups or registry values to your local installation.