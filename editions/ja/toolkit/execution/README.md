# イベントに応じたチェック実行

プローブとドリフトチェックを実行できる Python 環境に wheel をインストールします。`runner.example.json` をコピーし、例のオリジンを自身が運用するものに置き換え、レビュー済みベースラインと NGINX パスを指定します。対象引数のパスはレジストリのあるディレクトリを基準に解決します。ランナー自身のインタープリターでチェックを実行します。`fixture` 対象は plugin を読み込んで信頼済み pytest スイートを実行します。引数は独自テストを指すようにし、依存関係をインストールします。別ヘルパーインタープリターが必要なら `PQTLS_PYTHON` を設定します。フィクスチャ対象の working tree とテストは CI ジョブと同じ trust boundary 内に置いてください。

## 配信モードを選択

| モード | 入力と実行 | 出力 |
| --- | --- | --- |
| イベント trigger | 成功したデプロイまたは再読み込み hook から `pqtls-run trigger` を呼び出す。各イベント type は設定済み対象にルーティングされる。 | 対象ごとに JSON 結果 1 件。終了コードをパイプライン gate にできる。 |
| Stream | 1 行につき JSON object 1 個を `pqtls-run stream` に pipe する。完全なイベントはすぐ開始。 | 各イベント処理後に対象ごとの結果をフラッシュ。stdin は open のまま。 |
| バッチ | 同じ形式を `pqtls-run batch --batch-size 25` に pipe する。バッチが満杯になるか入力が閉じると実行開始。対象は順番に実行。 | バッチごとに JSON object 1 個。結果は入力イベントごとにグループ化。EOF で最後の未完成バッチをフラッシュ。 |
| Queue delivery | どの入力モードにも `--queue /path/to/checks.sqlite` を追加。バッチ内の受付処理は一つの transaction を共有。 | producer は commit 後に ack。別のローカルワーカーがチェックを実行して結果を保存。 |

デプロイパイプラインではイベントごとに安定した ID を渡します。再読み込み hook は再読み込み成功後にのみ送信してください。

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

入力行例は `{"id":"reload-42","type":"nginx.reloaded"}` です。レジストリが元の `execution` ディレクトリにある場合、フィクスチャ例では `ci.test` イベントが同梱アップロードスイートを選択します。イベントに含めるのは ID と登録済み type のみです。エンドポイント、引数、ルーティングは operator がレジストリで制御します。CI step、サービス hook、メッセージ consumer から CLI を呼び出せます。web 向けイベント受信側には別 adapter が必要です。

## 再試行設定

既定では Python チェックを 1 回実行します。`retries` は**追加試行回数**です。たとえば 2 なら合計 3 回です。ランナー全体のポリシーは `retry`、チェック type ごとの override は `check_types`、各対象固有の任意設定は `retry` に指定します。dictionary はこの順でマージします。名前付き操作の設定が有効値を上書きします。理由ごとの上限で総数をさらに減らせます。対象の `deadline` は retry/backoff を含む管理対象チェック全体を制限します（既定 120 秒）。

| Field | 意味 | 既定値 |
| --- | --- | --- |
| `retries` | 1 ジョブ内操作ごとの最大追加試行回数 | 0 |
| `delay`, `factor`, `cap` | 初回待ち秒数、倍率（固定 delay は 1）、最大待ち秒数 | 0.25, 2, 10 |
| `jitter` | 0～1 の割合。各待ち時間を `delay × (1 − jitter)` から現在の上限付き delay まで一様に抽選。 | 0 |
| `operations` | 操作ごとの override。利用可能名: `probe`、`resolve`、`config`、`hybrid_capable`、`classical_only`、`tls12`、`metrics`、`helper_start`。 | 継承 |
| `reason_limits` | 原因ごとの追加試行上限。0 でその原因の再試行を無効化。対応原因: `timeout`、`dns`、`name_resolution`、`connection_error`、`nginx_timeout`、`io_transient`、`helper_timeout`、`helper_busy`。 | 操作上限 |

例の設定は API プローブのタイムアウトに対して最大 1 回再試行し、全ジョブのプローブにおける `dns` 原因には最大 1 回の DNS 再試行を許し、NGINX 設定 dump の再試行を無効にします。ドリフト resolver では別の原因名 `name_resolution` を使用します。一連の transient エラーが混在する場合、原因別上限と操作全体の上限がどちらも適用されます。

スタンドアロン tool では内側の再試行ポリシーを JSON ファイルに保存し、以下の公開 option を使います。`PQTLS_RETRY_JSON` の環境既定値はファイルとマージします。スタンドアロンの `--retries` は一般設定と操作再試行数を上書きしますが、原因別上限は有効です。管理ジョブは解決済みレジストリポリシーを使います。

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

従来型ネゴシエーション、証明書検証失敗、明示的 TLS 拒否、確認済みドリフトは、それぞれ該当操作の terminal observation です。ヘルパー再試行は起動のみを対象とします。通常のチェック再試行では pytest アサーションやアプリケーションリクエストを再実行しません。クラッシュからの復旧は queue 済みスイート全体を再実行する場合があるため、再実行不能な副作用を持つテストには `--crash-retries 0` を選択してください。一時的なスナップショット書き込み失敗ではハンドシェイクを再実行せずに公開だけを再試行できます。スタンドアロンコマンドは再試行警告と上限到達エラーを JSON で stderr に出します。管理ランナーは診断を結果に含めます。

## Queue 操作と失敗処理

永続ローカル storage 上の書き込み可能ディレクトリに database を作成し、同じホストでワーカーを実行します。producer は各チェックの引数と解決済み再試行ポリシーを保存します。参照される CA、ベースライン、設定ファイルをワーカーから利用可能に保ちます。

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- database は複数 producer と単一ワーカーを受け付けます。一つのイベントに対する全対象はまとめて queue に入ります。capacity を超えるイベントは `queue_full` と exit 2 を返します。producer に同じ capacity を設定し、空きができたら拒否されたイベントを再送します。既定 capacity は未処理ジョブ 10,000 件です。
- 同じ ID と type を保持中に再送すると `duplicate` を返します。type が競合すると `id_conflict` です。inline 実行は ID 重複を含むすべての入力を実行します。
- ワーカーは完了結果を保存してから出力します。結果 commit 前に中断されるとジョブを再実行する場合があります。既定では起動を 1 回追加で許可します。`--crash-retries 0` では復旧時に明示的な中断ジョブエラーを記録します。チェック中にプロセスが kill されても、その試行中の child が完了する場合があります。metric 公開などの外部副作用は再実行可能なものとして扱ってください。この queue は上限付きクラッシュからの復旧を伴うローカル at-least-once 処理を想定しています。
- `work` は pending ジョブを処理し終了します。`--limit N` で実行数を制限し、`--follow` で次のイベントを待ちます。`result` は pending/running/completed 状態、開始回数、保存済み証拠を返します。その終了コードは lookup の結果を表します。チェックの成否には保存されたジョブ終了コードを確認します。prune は完了レコードと重複排除履歴を削除します。
- 無効イベントは該当行を示すエラーを返し、後続入力は続行します。ランナー設定不正、storage エラー、ジョブ deadline 超過、チェックプロセス失敗もエラーです。inconclusive チェックまたは運用失敗は exit 2、enforcement モードのポリシー違反は 1、正常実行は 0 です。report-only モードのプローブは従来型警告でも exit 0 の場合があります。フィクスチャ対象は pytest 判定、終了コード、最終 summary 行を報告します。テスト失敗は 1、pytest config/collection エラーは 2 です。バッチまたは drain では最大終了コードが採用されます。queued producer の exit 0 は受付だけを確認します。
- 完了した probe/drift ジョブは、metric スナップショット公開に失敗しても利用可能な TLS 証拠を保持します。厳しいジョブ deadline により完全な証拠が出る前にチェックが中断されることがあります。その証拠を扱う operator に database とログの access を制限してください。

## コレクターと統合

別の Rust プロセスが NGINX ログを継続的に追尾します。`--poll-ms`、`--retry-ms`、`--retry-max-ms`、`--max-retries` でコレクターごとの polling と取得元復旧を設定します。既定ポーリングは 100 ms、再試行は固定 100 ms、回数は無制限です。read 成功で連続失敗上限をリセットします。上限付き exponential backoff には最大 delay を増やします。上限到達後 follower は停止し、メトリクスエンドポイントは利用可能なまま `pqtls_live_log_source_up 0` を報告します。取得元を修復後に再起動してください。部分的/不正ログレコードは既存の上限付き parser とカウンターを引き続き使います。

GitLab Pushgateway 例は curl 配信用に `PQTLS_PUSH_RETRIES`、`PQTLS_PUSH_RETRY_DELAY`、`PQTLS_PUSH_TIMEOUT` を公開します。Alertmanager は Slack 通知のグループ化と配信を引き続き担当します。ジョブ再試行設定はチェックに適用されます。通知時刻は[Slack 統合](../monitoring/slack/README.md)で設定してください。
