# TLS 移行の監視

この package はデプロイ後に一度だけチェックを実行するか、既存 pytest 実行で収集された証拠を export します。2 つの取得元は別々の `check` ラベルを使い、それぞれ安定した service/environment のスナップショットを公開します。アプリプロセスに monitoring agent や SDK は不要です。

## デプロイ済み HTTPS サービスを試す

wheel がインストール済みで、ハイブリッド対応 OpenSSL 3.5+ に link された Python 3.15+ を持つ環境から実行します。例の URL はサービスに置き換えてください。private trust root には `--ca-file` を指定します。

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

TLS 1.3 ハンドシェイクを 1 回実行して証明書チェーンとホスト名を検証し、ネゴシエート済みグループ、duration、限定的な reason code を含む JSON を出力します。HTTP リクエストは送りません。代表的な従来型結果は `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}` です。DNS 失敗、タイムアウト、invalid 証明書、TLS 失敗、適さない local 実行時は個別 reason code と `inconclusive` 結果になります。TLS 1.2 のみのエンドポイントも TLS 1.3 ハンドシェイクは inconclusive になります。プローブは 1 つのハイブリッドグループ X25519MLKEM768 と 3 つの従来型グループを提示するグループします。結果は TLS 終端装置を含め、テスト経路で選ばれたグループを示します。

既定では正常に報告された finding はすべて終了コード 0 です。`--require-hybrid` を加えると従来型結果は 1、inconclusive は 2 を返します。入力/出力エラーは引き続きコマンドを失敗させます。メトリクスファイルはポリシー exit 前に書かれるので CI は失敗チェックの証拠を公開できます。

### プローブ出力の解釈

| JSON 結果と reason | 意味と次の確認 |
| --- | --- |
| `hybrid / negotiated` | このプローブは X25519MLKEM768 をネゴシエートした。`group` を確認。 |
| `classical / negotiated` | エンドポイントとプローブは提示された従来型グループを選択した。このプローブが到達した終端装置のグループポリシーを確認。 |
| `inconclusive / certificate_verification` | trust チェーンと URL ホスト名を確認。 |
| `inconclusive / tls_handshake` | ネゴシエーションが失敗。TLS 1.2 のみのエンドポイントは再現可能な原因の一つ。 |
| `inconclusive / dns`、`connection_error`、`timeout` | プローブホストから名前解決、到達性、ハンドシェイク応答を確認。 |
| `inconclusive / unsupported_runtime`、`local_tls_configuration`、`unrecognized_group` | プローブインタープリター、CA ファイル、グループ対応、および利用可能なら報告グループを確認。 |

`--require-hybrid` で exit が非 0 でも完全な JSON 結果とスナップショットが生成される場合があります。不正な CLI 引数は証拠収集前に code 2 で終了します。今回の invocation が書いたスナップショットのみ公開してください。再現コマンドと期待結果は[検証ガイド](../TESTING.md)を参照。

## 既存 pytest チェックを export

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` は別の対応ヘルパーインタープリターを引き続き指定できます。`--pqtls-metrics-file` がなければ pytest は telemetry を出しません。指定時、controller のみが xdist ワーカーの count を含む最終スナップショットを書き込みます。workload を代表する integration テストを選んでください。prototype の意図的な fallback と trust-failure テストを含めると、それらも観測結果を出します。pytest 終了コードはテストアサーションが決定します。ハンドシェイクがハイブリッドでも無関係なアプリケーションアサーションが失敗することがあります。

## メトリクス

| Metric | サンプルの意味 |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | 直近 run の観測数。result はハイブリッド、従来型、inconclusive。エンドポイントチェックは 1 件。フィクスチャは完了した request-bearing 接続ごとに 1 件。ハンドシェイク失敗と証拠のないフィクスチャは inconclusive。混在 run は複数結果を報告可能。 |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix 完了時刻。新たに完了したチェックとスクレイプ中の古いスナップショットの区別に使う gauge。 |
| `pqtls_last_run_duration_seconds{service,environment,check}` | 接続確立を含むエンドポイントチェック経過時間、またはフィクスチャの pytest セッション経過時間。 |

`check` は `deployed_endpoint` または `client_fixture` です。各 service/environment/check 識別情報につき producer と対象を 1 つにします。個別監視するエンドポイントには別の安定サービス name を使います。metric ラベルにホスト名、URL、パイプライン ID、commit、user、raw エラーメッセージは含まれません。詳細診断は JSON ジョブ成果物に保持します。これらのサンプルは synthetic チェックとテストトラフィックを表します。実際の end-user ハイブリッド adoption は TLS 終端装置から別途測定が必要です。

## ドリフト監視

ディスク上と実行時のポリシーアラートを独立させるには、[任意のドリフトチェック](../nginx/DRIFT.md)を導入します。missing-run アラート用の期待チェックは安定した `policy_drift` 識別情報で登録します。

## Prometheus と Alertmanager に接続

ツールキットアラートをチャンネルにルーティングし、復旧通知を受け取るには[任意の Slack 設定](slack/README.md)に従います。

**常駐ランナー。** ホストが Node Exporter を実行済みなら、メトリクスパスは設定済み textfile コレクターディレクトリ内の一意の `.prom` ファイルにします。tool はファイルを atomic に置換します。service/environment/check ごとに異なるパスを使います。共有 filesystem では各識別情報の書き込みを serialize します。

**一時 CI ランナー。** 同梱 [GitLab テンプレート](../ci/gitlab-pqtls.yml) は HTTPS PUT で各結果を Prometheus Pushgateway に公開できます。`PQTLS_PUSHGATEWAY` がなければローカル CI 成果物のみ保持します。ランナーのゲートウェイ access と trust root を設定し、Prometheus にゲートウェイをスクレイプさせ、下記ルールファイルを読み込みます。platform team は wheel、Python 実行時、curl を共有 CI image に配置できます。テンプレートを include したジョブの例:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

staging デプロイと promotion の間に `verify` stage を宣言します。デプロイジョブは dotenv レポートで `DEPLOYED_URL` を export します。ゲートウェイ URL は platform 設定で渡します。適切な場合 `PQTLS_ENFORCE=1` で gate を有効化します。ランナーの network パスと認証は実行間で一貫させます。decommission 時は retired サービスの一覧ルールとゲートウェイグループまたは textfile を削除します。

Prometheus `rule_files` から [pqtls.rules.yml](pqtls.rules.yml) をロードします。定期チェックでは [expected.example.yml](expected.example.yml) をコピーし、実際に期待する service/environment/check 識別情報を登録します。Prometheus を既存 Alertmanager に接続し、`severity` と `service` でアラートをルーティングします。

| アラート | 発火条件と運用対応 |
| --- | --- |
| `PQTLSHybridRegression` | High。過去 24 時間に同一識別情報でハイブリッドのみと記録された run の後、新鮮なチェックが従来型を観測。デプロイと TLS 設定を確認。 |
| `PQTLSClassicalObserved` | Warning。その直近の検証済ベースラインがない状態で新鮮なチェックが従来型を観測。migration coverage を確認。このアラートは regression アラートが該当中は抑制。 |
| `PQTLSCheckInconclusive` | Warning。新鮮な run にハンドシェイク失敗または証拠欠落が含まれる。原因をプローブ JSON または pytest 失敗で確認。 |
| `PQTLSCheckMissing` | Warning。期待チェックに 30 分より新しいサンプルがなく、その状態が 5 分継続。報告歴のない登録済チェックも対象。ランナー、公開、スクレイプを確認。 |

同梱 threshold は約 10 分ごとの定期チェックを前提とします。デプロイのみで動くジョブは数日間静かなのが正常な場合があります。missing-data アラートに登録するのは、定期 cadence も与えるか、schedule に合わせて時間枠を変更した場合だけにしてください。ルール評価時に新鮮な観測は該当状態を解除します。スナップショット collection はスクレイプ間の短い遷移を見落とす場合があります。CI JSON 成果物は各実行を保存します。

## ルールを検証

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

scenario は初回従来型観測、確定 regression、復旧、inconclusive 観測、stale スナップショット、未報告サービスを対象とします。Grafana で現在の coverage を chart 化するには、Prometheus table で `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check` を使用します。チェック年齢（秒）は `time() - pqtls_last_run_timestamp_seconds` です。

参考：[Prometheus batch-job メトリクス](https://prometheus.io/docs/practices/pushing/)、[alerting ルール](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)、[ルール tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)。
