# G7-3Q-Q2 — G5 recovery preparation

Status: **Q2P Production形式の合成復元エンジン実装済み。実Production RestoreとG7正式インストールはHOLD。** 既存Q2 Synthetic Restoreは19テストを維持。

## FINAL-A/B/C（2026-12-02）

`fixtures/real-g7-only-audit.json`は、指定の実インストーラとR2展開物、G5メイン38件＋Bridge3件を読み取り専用で再ハッシュして得た監査記録です。実G7_ONLY 15件のインストール相対パス・SHA256・サイズ・G5側の不在を記録し、個人パスやファイル内容は含めません。`tools/audit_real_package.py`で再生成できます。`tools/g7_residual.py`がこの15件をR5固定照合形式へ変換し、`production_restore_engine.py`は実監査記録がfixtureに存在するとき、その固定リストとの一致を追加検証します。

`tools/run_audited_rehearsal.py`は元ファイルを読み取り、マーカー付きの使い捨て合成fixtureへコピーして15件除去・41件復元・合成Registry 6値を検証します。元ファイルを再監査し、fixtureは成功・失敗に関係なく削除します。元G5バックアップの内容を含む一時fixtureは`fixtures/generated/`から外へ出さず、Gitに登録しません。

```powershell
python tools/audit_real_package.py --output fixtures/real-g7-only-audit.json
python tools/run_audited_rehearsal.py
python -m unittest discover -s tests -q
```

NSISの静的監査対象は`desktop/src-tauri/tauri.conf.json`、`windows/release-hooks.nsh`、既存R2展開物とビルド記録です。`currentUser`とPOSTINSTALLの自動統合無効を確認できます。実インストール・アンインストールのファイル削除、Run/Uninstall登録、WebView2の副作用は、検証済み使い捨てVMがないためHOLDです。

性能ツール`tools/performance_probe.py`は起動済みG7の実行ファイルSHA256を監査値と照合し、PIDと生成時刻で親子関係を確認したWebView2だけを合算します。WebView2のbrowser、renderer、GPU、utility等の役割別メモリも記録します。アプリ起動や通知注入はしません。隔離環境で安全な通知経路が用意できた場合、idle、notification、anna、leo、recovery、repeatedの6段階を同一PID・生成時刻で採取し、`tools/performance_gate.py`で暫定目標を判定します。今回の計測是正と軽量化判断は`G7-PERF-3-REPORT.md`を参照してください。

G7-PERF-5では、G7から起動した別アプリの子孫WebView2がG7群へ混入し得る点を是正しました。G7からWebView2だけでつながる枝を合算し、他アプリを経由する枝の根名・件数・WebView2数は別枠で記録します。提示された33件の内訳と185.7MiBは是正後の再測定まで確定扱いしません。詳細は`G7-PERF-5-REPORT.md`を参照してください。

```powershell
python tools/performance_probe.py --phase idle --samples 30 --interval 1 --output measurements/idle.json
python tools/performance_probe.py --phase notification --samples 30 --interval 1 --baseline measurements/idle.json --output measurements/notification.json
python tools/performance_probe.py --phase anna --samples 30 --interval 1 --baseline measurements/idle.json --output measurements/anna.json
python tools/performance_probe.py --phase leo --samples 30 --interval 1 --baseline measurements/idle.json --output measurements/leo.json
python tools/performance_probe.py --phase recovery --samples 30 --interval 1 --baseline measurements/idle.json --peak measurements/notification.json --output measurements/recovery.json
python tools/performance_probe.py --phase repeated --samples 61 --interval 10 --baseline measurements/idle.json --output measurements/repeated.json
python tools/performance_gate.py measurements
```

`measurements/`はGit管理外に作成してください。通知、Anna、Leo、繰り返し通知の各段階は検証済み隔離経路でのみ実施します。ツールは各段階のUTC時刻、サンプル数、CPU・Private Bytes・Working Setの平均と最大、子プロセス数、メモリ増減を記録します。目標は待機100MB以下・通知150MB以下・待機CPU平均1%未満、通知後の回復、10分以上での継続増加と子プロセス増殖なしです。現在は起動済みG7がなく、実測はHOLDです。

## Q2P Production形式の隔離復元

### R5 G7専用残余ファイル

R5ではG5のinstallation 13件とG7展開済みアプリ28件の`name`・`sha256`マニフェストを比較し、SAME 7件、CHANGED 6件、G7_ONLY 15件、G5_ONLY 0件を要求します。差分から生成した15件の名前・SHA256固定照合記録`g7-only-approved.json`と一致する場合だけ、合成installation内の該当ファイルを除去します。15件のハッシュが異なる場合、未知ファイルがある場合、リパースポイントや一部だけ除去済みの場合はHOLDです。15件を変更前に退避し、41件復元または6値更新で失敗したときは元へ戻します。レシートには除去数と残存検証数、ジャーナルには除去・補償結果を記録します。

R5用fixtureは`python tools/generate_production_fixture.py --with-g7`（Q2ディレクトリで実行）で作れます。このfixtureの名前と内容は架空で、上記の実監査済み15件とは区別します。Production Restore禁止を維持します。既存R01 fixtureと54テストは残余監査マニフェストなしの契約として維持します。

`tools/production_restore_engine.py` は既存Preflightの38メインレコード（`source`、`relative`、`sha256`）と3 Bridgeレコード（`name`、`sha256`）の形を検証します。復元先は`relative`からカテゴリ別固定ルートを使って独立に構築し、`source`との一致を確認します。実ファイル名が確認できないinstallationとchrome-extensionは固定名リストを仮定せず、Preflightと同じカテゴリ、件数、パス範囲、source照合で制約します。codex、state、baseline、bridgeはPreflightの名前制約を使います。

`tools/generate_production_fixture.py` が生成する`fixtures/generated/q2p-case-*`だけが実行可能な書き込み範囲です。仮想Windowsパスと全ファイル内容は架空です。実バックアップ、実レジストリ、実プロセスは読み書きしません。Registry Adapterは元スナップショット形式から指定6値を合成Registry Storeに反映します。Runの他アプリ値、他のファイル、Chrome拡張IDは変更しません。

```powershell
python tools/generate_production_fixture.py
python tools/production_restore_engine.py --environment Synthetic --mode Inspect --root <生成された絶対パス>
python tools/production_restore_engine.py --environment Synthetic --mode Plan --root <生成された絶対パス>
python tools/production_restore_engine.py --environment Synthetic --mode Rehearse --root <生成された絶対パス>
python tools/production_restore_engine.py --environment Synthetic --mode Restore --root <生成された絶対パス>
python -m unittest discover -s tests -v
```

`Restore`は合成ルートのマーカーを要求し、排他ロック、事前ハッシュ検証、プロセス状態検査、変更前退避、書き込み後検証、失敗時補償、ジャーナルとレシートを実行します。途中状態または不明な残余物を検出すると停止します。`--environment Production` はすべてのモードで拒否され、承認文字列、引数、環境変数で解除できません。既存PreflightのProduction Inspectは既存スクリプトのままです。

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
Clone/pull the branch to continue source code development, then install Node/Rust/Tauri dependencies. The Q2 preflight **cannot run as-is on another PC** because it expects backups and locations from the original PC. Use the isolated Synthetic Restore described below. Validate a production Restore workflow independently before deployment. Never apply another PC's backups or registry values to your local installation.

## Synthetic Restore implementation

## 構成

- `tools/G7-3Q-Q2-Restore-Preflight.ps1` は元PC専用の読み取りInspectと隔離Simulateです。既存の動作・契約は変更していません。
- `tools/restore_engine.py` はSyntheticのInspect、Simulate、Restoreを実行します。Productionは既存PreflightのInspectだけに接続し、その他のモードをHOLDで拒否します。
- `tools/generate_synthetic_backup.py` は合成バックアップ、合成レジストリ、合成プロセス状態を生成します。実バックアップを読みません。
- `fixtures/synthetic-contract.json` は件数などの説明用契約です。実機データは含みません。
- `tests/test_restore_engine.py` は正常系と障害注入の自動テストです。

## 合成実行

Python 3.10以降を使用します。追加パッケージは不要です。Q2ディレクトリで実行してください。

```powershell
python tools/generate_synthetic_backup.py
python tools/restore_engine.py --environment Synthetic --mode Inspect --root <生成された絶対パス>
python tools/restore_engine.py --environment Synthetic --mode Simulate --root <生成された絶対パス>
python tools/restore_engine.py --environment Synthetic --mode Restore --root <生成された絶対パス>
python -m unittest discover -s tests -v
```

生成先は`fixtures/generated/case-*`に固定されます。試験は自分で生成したケースだけを消去します。生成データ、レシート、リハーサルはリポジトリに入れないでください。

## 復元契約

Synthetic Restoreは次の順序で動作します。

1. 合成ルートの位置・マーカー、契約、バックアップ、合成Registry Storeを検証します。
2. 固定許可リストに41復元先を照合し、重複、パストラバーサル、リパースポイントを拒否します。
3. 41バックアップファイルのSHA256を確認します。
4. 合成プロセス状態のG5/G7停止を確認します。実プロセスに触れません。
5. 復元前の41ファイルとRegistry Store全体をメモリへ退避します。
6. 41ファイルを一時ファイルから置換します。
7. Registry Store内の指定6値だけを更新します。
8. 41ハッシュと6値を再照合し、レシートを`receipts/`へ記録します。全件PASSだけを成功とします。

途中失敗時は退避状態へ戻します。復旧に失敗した場合はレシートの`rollback`を`PARTIAL_FAILURE`として記録し、成功にはしません。無関係なファイルとレジストリ値は更新しません。Chrome拡張のIDを変更する処理はありません。

## 本番環境の境界

既存Q2エンジンのProduction Inspectは既存のPC固有Preflightをそのまま実行します。元PC以外では前提となるバックアップが存在せず、実行できません。既存Q2のProduction Simulate/RestoreはCLI入口で拒否します。Q2P新エンジンはProduction指定の全モードを拒否します。実インストール先、実レジストリ、Windows Runキー全体、G5/G7プロセス、G7インストーラ、旧Manage-Release Rollbackを操作するコードパスはありません。

既存のPreflightは38メインファイル（インストール13、Chrome拡張21、Codex Hook 1、リリース管理2、G5基準マニフェスト1）とNative Bridge 3、レジストリ6値を実機上で照合しました。G7候補のUI/通知受入れ6/6、NSISパッケージ監査26リソースハッシュ、隔離リハーサル41/41も従来の記録です。これらは本実装のSynthetic試験結果とは区別してください。

実際のフル本番復旧、G5再起動と通知確認は別工程です。G7本番更新のHOLDを維持します。
