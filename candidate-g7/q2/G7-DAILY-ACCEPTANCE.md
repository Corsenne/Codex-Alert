# G7 Daily v1.2.2 — Operational Acceptance

Date: 2026-12-03
Status: G7 DAILY CODEX ACCEPTED (user-observed)

## Deployment

- G7 standalone daily deployment
- G5 v1.2.1 installation retained
- NSIS production installer not executed
- G7 production installer acceptance remains HOLD

## Codex notification acceptance

| Test | Result |
| --- | --- |
| Completion blue banner | PASS |
| Leo voice once | PASS |
| Click stops voice and opens Codex | PASS |
| No duplicate notification | PASS |

Result: 4/4 PASS (user-observed).

Earlier G7 standalone notification acceptance: 6/6 PASS.

## Performance

- Idle CPU average previously measured: 0.003%.
- Post-correction G7-only memory acceptance: HOLD.
- WebView runtime optimization: not applied.
- Intermittent synthetic restore test failure:
  cause unresolved; subsequent regression runs PASS.
- No production memory or stability guarantee is implied.

## Outstanding

- Windows login autorun after reboot: not yet accepted
- Long-running operational stability: not yet accepted
- NSIS isolated install/uninstall effects: HOLD
- Production Restore: HOLD

This record documents daily usability, not final NSIS release.
