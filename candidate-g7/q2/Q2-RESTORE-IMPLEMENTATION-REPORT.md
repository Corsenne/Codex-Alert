# G7-3Q-Q2 Restore実装・試験結果

日付: 2026-12-02（Asia/Tokyo）
基準HEAD: `a3d9dca6a6019c52af747f612a990ce504d305ea`
対象ブランチ: `feature/codex-finish-alert-g0-g2`
本番更新: **HOLD**

## 実装

Synthetic専用の41ファイル復元、6値の合成Registry Store更新、SHA256検証、固定許可リスト、停止状態の合成確認、変更前退避、失敗時ロールバック、結果レシートを追加した。Productionは既存PreflightのInspectのみを許可し、SimulateとRestoreをCLI入口で拒否する。既存Preflightと説明用契約は変更していない。

## 試験

実行コマンド: `python -m unittest discover -s tests -v`（Q2ディレクトリ）
テスト件数: **19**
失敗件数: **0**
エラー件数: **0**

正常系ではInspect、隔離Simulate、41ファイルの復元後SHA256、6値、無関係ファイル・値、Chrome拡張の合成ID、再実行を検証。異常系ではバックアップ欠損、ハッシュ不一致、重複、パストラバーサル、リパースポイント検出（復元先、合成生成先、ルートマーカー）、未知の復元先、コピー途中とレジストリ途中の失敗、プロセス稼働中、権限不足、ロールバック部分失敗、Production Restore/Simulate要求、合成範囲外ルートを検証した。リパースポイントと権限不足は障害注入で検証した。実ユーザーデータ、実バックアップ、実レジストリを使用していない。

## 完了ゲート

| ゲート | 結果 |
| --- | --- |
| Q2_SYNTHETIC_RESTORE_41_PASS | PASS |
| Q2_SYNTHETIC_REGISTRY_6_PASS | PASS |
| Q2_RESTORE_FAULT_TESTS_PASS | PASS |
| Q2_PRODUCTION_RESTORE_BLOCKED_PASS | PASS |
| Q2_SOURCE_SCOPE_PASS | PASS |
| Q2_FULL_SYNTHETIC_ACCEPTANCE_PASS | PASS（19件、失敗0件） |

## 変更ファイル

- `q2/README.md`（更新）
- `q2/tools/restore_engine.py`（追加）
- `q2/tools/generate_synthetic_backup.py`（追加）
- `q2/tests/test_restore_engine.py`（追加）
- `q2/.gitignore`（追加、合成生成物とPythonキャッシュを除外）
- `q2/Q2-RESTORE-IMPLEMENTATION-REPORT.md`（追加）

`desktop`の既存追跡ソース、`q2/tools/G7-3Q-Q2-Restore-Preflight.ps1`、`q2/fixtures/synthetic-contract.json`は変更していない。コミット・プッシュしていない。Production Restore、G7本番更新はHOLDを維持する。
