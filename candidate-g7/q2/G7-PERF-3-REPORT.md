# G7-PERF-3 軽量化・プロセス計測是正

日付: 2026-12-02（Asia/Tokyo）
ブランチ: `feature/codex-finish-alert-g0-g2`
開始HEAD: `f624d20afafdcc3cefeb281b8655fa8cfa8d124d`
G7本番更新: **HOLD**

## 計測の是正

`performance_probe.py`はG7本体の実行ファイルSHA256で対象PIDを特定した上で、CIMの`CreationDate`と`Get-Process`の`StartTime`をUTCで照合する。各親子リンクでも子の生成が親より後であることを要求し、PID再利用を示す古い子を除外する。ChatGPTやCodexなど、G7を祖先に持たないプロセスは合算しない。G7本体と関連WebView2子孫のみPrivate Bytes、Working Set、CPUを合算する。6段階の比較でもPIDと生成時刻の組を要求する。

WebView2のコマンドラインからbrowser、renderer、GPU、audio utility、other utility等を分類し、役割別の件数・Private Bytes・Working Setを記録する。生のコマンドラインや実行パスは測定結果に出力しない。役割を取得できないプロセスがある場合は性能受入ゲートをPASSにしない。Microsoftの[WebView2プロセスモデル](https://learn.microsoft.com/microsoft-edge/webview2/concepts/process-model)ではbrowser、renderer、GPU、Audio service等が説明されている。

## Rust/Tauri構成と軽量化判断

`desktop/src-tauri/tauri.conf.json`には`main`のWebViewウィンドウが1つ、`lib.rs`にはトレイが1つ定義される。`visible:false`だがWebViewはアプリ起動時に作成され、フロントエンドのリスナー登録と`ui_ready`の後に非表示になる。通知完了時も`hide()`するため、現行の待機中にWebView2プロセスが残ることは設計から説明できる。Rust側のFIFOは最大64待機、音声は通知表示後に再生され、クリック・閉じる・タイムアウト時に停止して次へ進む。

Tauriには[実行時のWebviewWindow生成API](https://docs.rs/tauri/latest/tauri/webview/struct.WebviewWindowBuilder.html)があるが、Windowsでは同期コマンドやイベントハンドラからの生成にデッドロックの注意がある。現行IPCは`ui_ready`を最大約2秒待ち、未完了なら`ui-not-ready`で通知を拒否する。`main`へのイベント送出も前提にするため、最初の通知まで生成を遅らせるには初回イベントの保留・再送、起動失敗、音声開始時刻、FIFO、ChatGPT/Codex連携の再設計が必要となる。

バナー後の`hide()`はWebView解放ではない。[Tauriの`close()`](https://docs.rs/tauri/latest/tauri/webview/struct.WebviewWindow.html)は`CloseRequested`を発行し、現行ハンドラが閉鎖を阻止する。`destroy()`は強制破棄であり、既存のリスナーと次通知の表示経路を失う。さらにMicrosoftは、WebView2のbrowserプロセス終了と資源解放は全コントロールの終了後に発生すると説明している（[プロセス関連イベント](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/process-related-events)）。破棄直後のメモリ削減は保証できない。

Anna・Leo音声、FIFO、クリック、通知順序、Chrome連携の6/6を再受入できる隔離実行経路とG7実測プロセスがないため、ランタイムの遅延生成・破棄は実装しなかった。通知機能を守る判断であり、軽量化の可否は**HOLD**。

## 実測と内訳

| 指標 | 改善前 | 改善後 |
| --- | --- | --- |
| G7本体Private Bytes | 約9.39MB（依頼時の提示値、今回再測定できず） | HOLD（ランタイム変更なし、G7未起動） |
| 関連WebView2合計 | 約176MB（依頼時の提示値、親子・生成時刻を再検証できず） | HOLD |
| WebView2 browser / renderer / GPU / utility別 | HOLD（プロセス未起動） | HOLD |
| 待機中CPU、通知時・終了後、繰り返し | HOLD | HOLD |

2026-12-02の読み取り専用試行は`APP_PROCESS_NOT_RUNNING`、サンプル数0。役割別メモリ、100MB暫定目標、削減量をPASSとはしない。G5を変更せず、G7インストーラを実行せず、他アプリやWebView2を停止していない。

## 試験と残余HOLD

計測器にはPID再利用、開始時刻不一致、無関係なG5/ChatGPT系プロセスの除外、役割分類、6段階の同一プロセス判定の自動テストを追加した。`python -m unittest discover -s candidate-g7/q2/tests -q`は**91件PASS、失敗0、エラー0、スキップ0**（既存86件＋新規5件）。`npm test`は**12件PASS、失敗0**、`cargo test --locked --offline`は**13件PASS、失敗0**。Rustに既存の未使用コード等の警告はあるがテストは成功した。G7の通知6/6を実行時に再測定する試験は、G7未起動のためHOLD。

残るのは、既存G5と競合しない隔離G7試験プロセスでの役割別実測と、遅延生成・破棄案の6/6機能受入・改善前後比較である。実測なしのランタイム変更と本番更新はHOLD。コミット・プッシュはしない。
