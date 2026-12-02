# Finish Alert Unified G7 FINAL-A/B/C 統合監査

日付: 2026-12-02（Asia/Tokyo）
ブランチ: `feature/codex-finish-alert-g0-g2`
開始HEAD: `1f92defb4b30e059a7a3c702db055f5e1f28976f`
判定: **本番導入HOLD**

## FINAL-A：実ファイル15件の固定

指定インストーラのSHA256は`372241A45F027654532A45C56A63962618A7DA02A5DECFA5A02CD66C49F215F5`で一致。実G5バックアップはメイン38件、Bridge3件の全SHA256がマニフェストと一致。現在のG5インストールフォルダも13件の相対パスと全SHA256がバックアップと一致した。G5 installation 13件と既存R2展開物のアプリ配置候補28件を比較し、SAME 7、CHANGED 6、G7_ONLY 15、G5_ONLY 0を再確認した。R2展開物の別6件は`$PLUGINSDIR`内のNSIS補助ファイルで、アプリ配置候補から除いた。

実15件のインストール相対パス、SHA256、サイズ、G5バックアップ側・現在のG5インストール側の不在、除去候補判定を`fixtures/real-g7-only-audit.json`に固定した。個人の絶対パス、バックアップ内容、レジストリ値は含めていない。現在のG5本体EXEハッシュはビルド記録の期待値`9F2FA9EB44CB5E528148D56388B4FFCCE3C151901AC00830EB06F3C9BD4F0413`と一致した。

R5エンジンは、実監査記録が隔離fixtureにある場合、そこから得た名前・SHA256の15件とR5固定リストの完全一致を要求する。不一致、未知ファイル、リンク、部分除去済みはHOLD。実ファイル削除は行っていない。

## FINAL-B：NSISと隔離復元

Tauri設定はNSIS `currentUser`、POSTINSTALLフックは自動統合無効。既存ビルド記録の状態は`BUILD_ONLY_PENDING_PACKAGE_AUDIT`であり、実インストール挙動の証明にはならない。R2展開物の28件とG5バックアップの13件の差分を再照合した。

`run_audited_rehearsal.py`で実バックアップ・展開物を使い捨てのマーカー付きfixtureへコピーし、**実監査済み15件の除去、G5 41件のSHA256一致、合成Registry Storeの指定6値、15件残存なし**をPASSとした。元入力は試験後に全件再監査して不変を確認し、fixtureを削除した。Chrome拡張21件、Codex Hook 1件、state 2件、baseline 1件、Native Bridge 3件は41件検証に含む。Chrome拡張IDや実レジストリは変更していない。失敗時補償、未完了ジャーナル、プロセス競合は既存R5の合成テストで検証した。

実NSISインストール・アンインストールでのみ分かる配置、Run/Uninstall登録、WebView2導入・削除、副作用は**HOLD**。検証済みの使い捨てVMは確認できず、実インストール試験は行っていない。

## FINAL-C：軽量性能

`performance_probe.py`を追加した。実G7 EXEのSHA256で対象PIDを確認し、実際の親子関係にあるWebView2子プロセスだけを合算する。段階別にUTC時刻、サンプル数、CPU・Private Bytes・Working Setの平均・最大、子プロセス数、メモリ増減を記録する。`performance_gate.py`は6段階の欠測、PID変更、10分未満の繰り返し観測をHOLDとし、暫定の100/150MB、待機CPU1%未満、回復、増加傾向、子プロセス増殖を判定する。

読み取り専用の待機測定を試みたが、**G7本体プロセスが未起動**で、サンプル数0、実測HOLD。通知・Anna・Leo・回復・100回通知・長時間試験は安全な隔離注入経路がないため実施していない。CPU・メモリ目標をPASSとは扱わない。

## 自動試験とゲート

開始前の既存70件はPASS。FINAL追加16件もPASS。最終全回帰: `python -m unittest discover -s candidate-g7/q2/tests -q`で**86件PASS、失敗0、エラー0、スキップ0**（user PCで再実行）。

| ゲート | 判定 |
| --- | --- |
| G7_FINAL_A_REAL_15_HASH_PASS | PASS |
| G7_FINAL_A_RESIDUAL_CONTRACT_PASS | PASS |
| G7_FINAL_B_SYNTHETIC_RECOVERY_PASS | PASS |
| G7_FINAL_B_NSIS_STATIC_AUDIT_PASS | PASS（静的資料の範囲） |
| G7_FINAL_B_ISOLATED_INSTALL_ACCEPTANCE_PASS | HOLD |
| G7_FINAL_C_PERFORMANCE_MEASUREMENT_PASS | HOLD |
| G7_FINAL_FULL_REGRESSION_PASS | PASS（86件、失敗0、エラー0、スキップ0） |

## 変更ファイル

- `fixtures/real-g7-only-audit.json`（実15件のハッシュ・サイズ監査記録）
- `tools/audit_real_package.py`（読み取り専用の再監査）
- `tools/g7_residual.py`（実監査記録からR5固定照合形式へ変換）
- `tools/production_restore_engine.py`（実監査記録との追加照合）
- `tools/run_audited_rehearsal.py`（使い捨て隔離試験）
- `tools/performance_probe.py`、`tools/performance_gate.py`（読み取り専用測定・暫定ゲート）
- `tests/test_final_release.py`（追加自動テスト）
- `README.md`、`.gitignore`、`G7-FINAL-ABC-REPORT.md`（手順・除外設定・報告）

## 本番導入に必要な未完了条件

1. 検証済みの使い捨てVMで、NSIS実インストール・アンインストールの配置と副作用を確認する。
2. 既存G5と競合しない隔離環境・安全な通知注入経路で、6段階の実CPU・メモリと長時間傾向を測定する。

Production RestoreとG7本番インストールはHOLD。コミット・プッシュは実施していない。
