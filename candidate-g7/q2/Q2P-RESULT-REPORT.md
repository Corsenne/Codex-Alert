# G7-3Q-Q2-P R01 結果

日付: 2026-12-02（Asia/Tokyo）
作業PC: user PC
ブランチ: `feature/codex-finish-alert-g0-g2`
開始HEAD: `610672edccae354a65b4c0748d96b7a0a060b8a6`

## 実装

Production形式の38メインレコードと3 Bridgeレコードを合成環境で検証・マッピングする独立エンジンを追加した。復元先は`relative`からカテゴリ別の固定ルートと既存Preflightの許可条件で構築し、`source`を照合する。実ファイル名未確認のinstallationとchrome-extensionに架空のProduction固定名リストは適用していない。Bridge 3件とcodex/state/baselineの固定名、6レジストリ値のキー表記・型・範囲を検証する。

書き込みはマーカー付き`fixtures/generated/q2p-case-*`内の合成ファイルとJSON Registry Storeだけ。元バックアップを変更せず、実PCのレジストリ、G5/G7プロセス、インストーラを操作しない。`--environment Production`は全モードで拒否する。InspectとPlanは読み取り専用。Rehearseは隔離コピー。Restoreは排他ロック、事前検証、変更前退避、補償、ハッシュ再検証、ジャーナル、レシートを持つ。

## user PCでの試験

開始前: `python -m unittest discover -s candidate-g7/q2/tests -p test_restore_engine.py -v` → **19件PASS、失敗0、エラー0、スキップ0**。

最終: `python -m unittest discover -s candidate-g7/q2/tests -v` → **54件（既存19件＋新規35件）PASS、失敗0、エラー0、スキップ0**。

新規テストは41件マッピング、41ハッシュ、6値、無関係なファイル・値、再実行、ジャーナル・レシート、バックアップ不変、欠損・改ざん、source不一致、重複・未許可先、トラバーサル・UNC・絶対パス・リパースポイント、競合・権限・容量、コピー・Registry途中失敗、補償部分失敗、多重実行、プロセス稼働・不明、中断・残余物、Production実行禁止を含む。ファイルロック、権限、容量、補償失敗は合成障害注入で検証した。

## 受入ゲート

| ゲート | 結果 |
| --- | --- |
| Q2P_PRODUCTION_SCHEMA_MAPPING_PASS | PASS |
| Q2P_RESTORE_41_SYNTHETIC_PASS | PASS |
| Q2P_REGISTRY_6_SYNTHETIC_PASS | PASS |
| Q2P_FAULT_AND_ROLLBACK_PASS | PASS |
| Q2P_PRODUCTION_EXECUTION_BLOCKED_PASS | PASS |
| Q2P_EXISTING_19_TESTS_PASS | PASS |
| Q2P_FULL_ACCEPTANCE_PASS | PASS（54件、失敗0、エラー0、スキップ0） |

## 変更ファイル

1. `tools/production_restore_engine.py`
2. `tools/generate_production_fixture.py`
3. `tests/test_production_restore.py`
4. `README.md`
5. `Q2P-RESULT-REPORT.md`

既存Synthetic Restore、Preflight、G7デスクトップソースは変更していない。開始時からの未追跡`candidate-g3c/native-host/Cargo.lock`、`candidate-g4/native-host/Cargo.lock`、`candidate-g6/`にも触れていない。コミット・プッシュは実施していない。

## 残余HOLD

実Production RestoreとG7正式インストールはHOLD。今回の試験はProduction形式を模した架空データだけを使い、実G5バックアップや実レジストリへの適用可能性を示すものではない。
