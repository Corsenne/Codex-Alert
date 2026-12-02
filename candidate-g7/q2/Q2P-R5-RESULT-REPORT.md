# G7-3Q-Q2P-R5 残余ファイル対応結果

日付: 2026-12-02（Asia/Tokyo）
ブランチ: `feature/codex-finish-alert-g0-g2`
開始HEAD: `9ce66d2bc55823a6535c255301b658d6afd69fb0`

## 実装

G5 installation 13件とG7展開済みアプリ28件の名前・SHA256マニフェストから差分を生成する。SAME 7件、CHANGED 6件、G7_ONLY 15件、G5_ONLY 0件以外は拒否する。G7_ONLYの固定照合記録は差分から生成し、Restore時に再計算して完全一致を要求する。

合成installation内の15件は、名前とSHA256の両方が一致する場合だけ変更前状態をメモリへ退避して除去する。41ファイルと6値の復元後に15件の不在を確認する。途中失敗時は41件、6値、15件を補償復旧し、部分失敗は`PARTIAL_FAILURE`と未完了ジャーナルで保持する。レシートとジャーナルに除去数、残存確認数、失敗、補償結果を記録する。未知ファイル、ハッシュ不一致、一部除去済み、リパースポイントはHOLDとする。

既存R01 fixtureにはG7残余監査マニフェストがないため、従来の54テストは旧契約で維持する。R5 fixtureの28件・15件の名前と内容はすべて架空。実監査済み15件のファイル名とSHA256はリポジトリ内に見当たらず、実Production用固定リストは作成していない。

## 試験

- 編集前の既存54件: `python -m unittest discover -s candidate-g7/q2/tests -q` → 54件PASS、失敗0、エラー0、スキップ0。
- R5新規16件: `python -m unittest discover -s candidate-g7/q2/tests -p test_g7_residual.py -v` → 16件PASS、失敗0、エラー0、スキップ0。
- 最終全件: `python -m unittest discover -s candidate-g7/q2/tests -q` → **70件（既存54件＋R5新規16件）PASS、失敗0、エラー0、スキップ0**。

## 受入ゲート

| ゲート | 結果 |
| --- | --- |
| R5_G7_ONLY_15_MAPPING_PASS | PASS（合成差分15件） |
| R5_SYNTHETIC_RESIDUAL_CLEANUP_PASS | PASS |
| R5_G5_RESTORE_41_PASS | PASS |
| R5_REGISTRY_6_PASS | PASS |
| R5_FAULT_ROLLBACK_PASS | PASS |
| R5_EXISTING_54_TESTS_PASS | PASS（最終70件に含む） |
| R5_PRODUCTION_EXECUTION_BLOCKED_PASS | PASS |

## 変更ファイル

- `tools/g7_residual.py`（追加）
- `tools/production_restore_engine.py`（更新）
- `tools/generate_production_fixture.py`（更新）
- `tests/test_g7_residual.py`（追加）
- `README.md`（更新）
- `Q2P-R5-RESULT-REPORT.md`（追加）

既存G5バックアップ41件、既存Synthetic Restore、Preflight、Chrome拡張ID、外部Native Bridgeには変更を加えていない。コミット・プッシュはしていない。

## 残余HOLD

実Production Restore、G7本番更新、NSIS実インストール・削除動作の評価はHOLD。実監査済み15件の名前・SHA256が未収録のため、実ファイルに対する除去判定は行っていない。
