# G7-PERF-5 軽量化最終評価

日付: 2026-12-02（Asia/Tokyo）
開始HEAD: `f624d20afafdcc3cefeb281b8655fa8cfa8d124d`
本番更新・Production Restore: **HOLD**

## 提示された待機実測

| 指標 | 提示値 | 評価 |
| --- | ---: | --- |
| CPU平均 | 0.003% | 1%未満。CPU変更は不要 |
| G7本体Private Bytes | 約9.39MiB | 本体は小さい |
| プロセス群Private Bytes最大 | 185.7MiB | 暫定100MiB超過。ただし子孫帰属を再計算する必要あり |
| プロセス群Working Set最大 | 367.7MiB | 同上 |
| WebView2 | 6プロセス | 現行計測器が別アプリ配下を含めた可能性あり |
| GPU / Renderer / Browser | 約83.7 / 38.2 / 32.8MiB | 提示された役割別値。補助プロセス分と帰属の再確認が必要 |
| 予期しない子孫 | 33件 | G7から開いた別アプリとその子孫が含まれ得る。元スナップショットなしでは個別判定不可 |
| PID再利用除外 | 0件 | 生成時刻による除外は発生していない |
| Private Bytes増加 | なし | 観測期間内の増加はない。長時間の安定性とは区別する |

これらは依頼時に提示された測定値。作業中にG7プロセスは確認できず、同条件の再測定と改善後測定は行えなかった。185.7MiBをG7固有の確定値として軽量化実装の根拠にはしない。

**性能受入の最終評価はHOLD。** CPU 0.003%は暫定1%目標内。旧方式での185.7MiBは100MiB目標超過だが、別アプリWebView2の混入可能性があるため、是正後のG7固有メモリ判定は未確定。通知時150MiBと6/6動作も今回の実測対象外。

## 計測器の是正と33件の扱い

前の計測器は生成時刻を確認した「G7の全子孫」からWebView2を選んでいた。そのため、G7のクリック遷移等で起動された別アプリのWebView2まで合算する余地があった。今回、**G7→WebView2→WebView2…だけの枝**をG7のWebView2群とし、非WebView2アプリを経由する枝は別枠へ移した。別枠は外部アプリの根名・子孫数・WebView2数を記録する。生のコマンドライン、パス、他アプリのメモリをG7群の結果に出さない。是正後の測定には帰属方式`g7-owned-webview-branch-v2`を記録し、旧形式の測定は性能ゲートでHOLDにする。

合成テストでは、G7直下から起動したChatGPT/Codexと、その先のWebView2がG7のメモリ合計から除外されることを確認した。別アプリ枝が残る測定は性能ゲートをHOLDにして個別確認を求める。33件の実際の名前・親子関係を示すスナップショットは作業場所に見当たらず、**33件がすべて誤認識だったとは判定しない**。G7が再び安全に稼働する隔離環境で、是正後の計測器による再採取が必要。

## 常駐理由と軽量化方針

Tauri設定は`main` WebViewウィンドウ1つ、Rust側はトレイ1つ。ウィンドウは`visible:false`でも起動時に生成され、UIリスナー登録後に隠される。通知終了時も`hide()`であり、WebViewは破棄されない。このため待機中のWebView2残存は現行構成から説明できる。

遅延生成は技術的に可能だが、現行IPCは`ui_ready`を最大約2秒待ち、未準備なら通知を拒否する。初回通知を遅延・欠落させずに変えるには、受信、FIFO、表示確認、Anna/Leo音声開始、クリック遷移を横断する再設計と6/6受入が必要。終了後の`close()`は現行CloseRequestedハンドラが隠すだけで、`destroy()`はリスナーを失う。WebView2はbrowser、renderer、GPU、補助プロセスを持ち、全コントロール終了後もbrowserプロセスの終了確認まで資源解放を断定できない（[Microsoftのプロセスモデル](https://learn.microsoft.com/microsoft-edge/webview2/concepts/process-model)、[プロセス終了イベント](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/process-related-events)）。提示値ではGPUが最大の役割別内訳だが、ハードウェアアクセラレーション無効化は透明バナーの描画・音声・CPU負荷の回帰リスクがある。browserとrendererも通知UIの基盤であり、表示内容の小変更だけで100MiBに収める根拠はない。いずれも是正後の役割別再測定なしには採用しない。

**方針: 通知ランタイムは現行方式を維持する。** 100MiB目標だけを理由にWebView強制終了や未検証の遅延生成を実装しない。今回の最小変更は計測帰属の是正のみ。

## 回帰と前後比較

`python -m unittest discover -s candidate-g7/q2/tests -q`は**94件PASS、失敗0、エラー0、スキップ0**（基準の86件を維持）。デスクトップの`npm test`は**12件PASS**、`cargo test --locked --offline`は**13件PASS**、いずれも失敗0。ランタイムに変更がないため、Anna/Leo、シアン／ブルーバナー、クリック、FIFO、Chrome連携の既存コード経路は維持した。実行時の6/6再受入は今回行っていない。

| 比較 | 変更前 | 変更後 |
| --- | --- | --- |
| G7本体Private Bytes | 提示値 約9.39MiB | 実測HOLD |
| WebView2込みPrivate Bytes最大 | 提示値 185.7MiB（帰属未再検証） | 是正後実測HOLD |
| WebView2役割別 | 提示値 GPU 83.7 / Renderer 38.2 / Browser 32.8MiB | 是正後実測HOLD |
| 通知機能6/6 | 従来の受入記録あり | 実行時再受入HOLD |

## 変更ファイルと残余HOLD

- `tools/performance_probe.py`：G7所有WebView2と外部アプリ枝を分離。
- `tests/test_final_release.py`：ChatGPT/Codex子孫の除外回帰を追加。
- `README.md`：計測結果の帰属説明を更新。
- `G7-PERF-5-REPORT.md`：本評価。

残余HOLDは、33件の元スナップショット確認と是正後の同条件再測定、隔離環境での6/6実行時受入、実装する場合の遅延生成／破棄の効果・安全性検証。G5本番・実レジストリ・インストーラは変更しない。コミット・プッシュはしない。
