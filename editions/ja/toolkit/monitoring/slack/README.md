# ツールキットアラートを Slack に送信

TLS アラートの発火時と解除時に Slack メッセージを受け取りたい team は、この統合を有効化します。Prometheus がツールキットルールを評価し、Alertmanager が通知をグループ化して Slack incoming ウェブフックに対応するチャンネルへ配信します。Slack 配信は NGINX リクエストパスと独立しています。Slack を無効にしてもコレクター、プローブ、フィクスチャは実行できます。

## チャンネルを接続

1. workspace の Slack app で Incoming Webhooks を有効にします。**Add New ウェブフック to Workspace** を選び、配信先チャンネルを選択して app を認可します。現在の incoming ウェブフックはそのチャンネルに紐付いています。[Slack incoming ウェブフック setup](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. 完全なウェブフック URL を secret として保存し、Alertmanager が読める `/run/secrets/pqtls-slack-webhook` ファイルにマウントします。ファイルの内容は URL のみです。別パスにマウントする場合は受信側の `api_url_file` を変更します。URL を Git や CI 成果物に含めないでください。
3. [receiver.yml](receiver.yml) を既存 Alertmanager 設定の **receivers** list にマージします。例チャンネル名をウェブフックが認可されたチャンネルに変更します。[route.yml](route.yml) は、同じアラートを消費しうる既存 child より前に **route.routes** にマージします。両ファイルは YAML list fragment です。[Alertmanager configuration](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. 完全な設定に対して `amtool check-config /path/to/alertmanager.yml` を実行し、通常のデプロイプロセスで Alertmanager を再読み込みします。既存環境では `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector` でサービスラベルのルーティングも確認します。
5. ツールキットの[fixture/probe ルール](../pqtls.rules.yml) および/または[リアルタイムコレクタールール](../../collector/examples/pqtls-live.rules.yml) を Prometheus にロードします。Prometheus が Alertmanager にアラートを転送するようにします。すでに接続済みなら再利用します。同一ホスト上のサービスに対する最小 Prometheus 例:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

別 container/machine では Prometheus から到達可能な Alertmanager サービス address を使います。既存 silence、inhibition ルール、通知 time 時間枠は引き続き適用されます。

## Slack に表示される内容

| 取得元 | アラート例 | メッセージ context |
| --- | --- | --- |
| デプロイプローブ | `PQTLSHybridRegression` | サービス、環境、チェック、ルール summary |
| メトリクス有効の pytest フィクスチャ | `PQTLSClassicalObserved` | サービス、環境、チェック、ルール summary |
| ポリシードリフト | `PQTLSPolicyDrift` | サービス、環境、チェック、対象 dimension（ディスクまたは実行時） |
| リアルタイム NGINX コレクター | `PqTlsLiveClassicalShareHigh` | 存在時はジョブとインスタンス、およびルール summary |

incident 中のメッセージ title は `FIRING` で始まり、グループが解除されると `RESOLVED` で始まります。resolved 通知はルール condition がクリアされたことを意味します。たとえば全クライアントがハイブリッドをネゴシエートするようになった保証ではありません。

ルートはツールキットアラート名の `PQTLS` と `PqTlsLive` prefix に一致します。初回グループを 30 秒待ち、その後の変更は 5 分間隔でバッチ化し、継続アラートは 4 時間後に再通知します。operator は調整可能です。`continue: true` のため後続で一致する sibling ルートも通知できます。fallback 専用の親受信側は child が一致すると skip されます。既存 destination にもアラートを送るには、明示的に一致する sibling とするか、適切な既存受信側に Slack 設定を追加します。マージ後のルーティング tree でツールキットアラートと無関係なアラートを一つずつ検証してください。

無効化には Slack child ルートと受信側を削除して再読み込みします。チャンネル変更時は新チャンネル用ウェブフックを作り、マウントされた secret と受信側設定を更新します。

<a id="verify-locally"></a>

## ローカル検証

Alertmanager と amtool が利用可能な状態で、展開済みツールキット root から実行します。

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

テストはマージ済み設定を検証し、実際の Alertmanager を起動し、API 経由で synthetic アラートを送信して、ローカル HTTP サーバーに届く Slack attachment payload を検査します。4 取得元すべての firing/resolved 通知、以前からの destination の維持、無関係アラートが Slack に出ないことを確認します。グループ interval を短縮し、Slack credential は不要です。実 Slack 配信にはチャンネルウェブフックと有効なデプロイが必要です。
