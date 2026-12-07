# ダッシュボードとデプロイレポート

## Grafana でリアルタイムに確認する

Docker Compose と Python 3 が利用できる Linux ホストで、ツールキットを展開したディレクトリから `sh visibility/start.sh` を実行します。`visibility/.env` に記載された初期パスワードで `admin` としてログインし、`http://127.0.0.1:3000/d/pqtls-overview` の **TLS migration evidence** を開きます。起動スクリプトは Grafana、Prometheus、テキストファイル用のエクスポーターを設定し、ループバックアドレスで待ち受けさせます。環境ファイルは第三者が読めないように管理してください。Grafana と Prometheus のデータは永続ボリュームに保存されます。停止するには visibility ディレクトリで `docker compose stop` を実行します。

NGINX と同じホスト上で Rust コレクターを起動します。メトリクスの既定の取得先は `127.0.0.1:9469` です。`visibility/prometheus/collectors.json` にサービス名と環境名のラベルを、`visibility/prometheus/expected.rules.yml` に実施する予定のチェックを設定してください。フィクスチャ、エンドポイント、ドリフトの各スナップショットは `visibility/snapshots/` に個別の `.prom` ファイルとして保存します。別の保存先を使う場合は、起動前に既存の読み取り可能なディレクトリを `PQTLS_SNAPSHOT_DIR` に指定してください。スナップショットの生成時にも同じサービス名と環境名を使います。ルールを編集したら Prometheus を再起動します。構成例で監視するサービスと環境は uploads-api/staging です。

ダッシュボードには、フィクスチャとエンドポイントでの観測結果、ディスク上の設定と実行時の挙動それぞれのドリフト、観測からの経過時間、実トラフィック、従来型グループの割合、ログ取得元とメトリクス収集の稼働状況、予定したチェックの欠測が表示されます。各パネルには設定済みの取得元からのデータが必要です。既存の Grafana を使うには、このディレクトリにある `grafana/dashboards/pqtls.json` をインポートし、UID が `pqtls-prom` の Prometheus データソースを登録します。収集ジョブと監視対象を定義するルールも既存の Prometheus に組み込んでください。付属の Compose 構成のループバック URL は、Linux のホストネットワークを前提とします。

## デプロイごとに HTML と PDF を生成する

ReportLab を含む reports オプションを指定して wheel をインストールします。新しい証跡ディレクトリを用意し、同じデプロイから次のファイルを集めます。チェックに失敗した場合も、プロセスが返した元の終了コードを保存してください。いずれの入力も省略できます。省略した項目は両方のレポートに欠測として表示されます。

| 取得元 | 入力ファイル |
|---|---|
| フィクスチャ | pytest が生成した `fixture.prom` と、pytest の終了コードを記録した `fixture.exit` |
| エンドポイントのプローブ | `probe.prom` と `probe.exit`。必要に応じて標準出力の `probe.json` |
| ドリフトチェック | `drift.prom` と `drift.exit`。必要に応じて標準出力の `drift.json` |
| コレクター | 対象のコレクターからメトリクスを正常に取得したときの `collector.prom` と、取得時刻を Unix 秒で記録した `collector.time` |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

`report.html` はブラウザーで閲覧でき、`report.pdf` は共有に使えます。構造化された結果は `report.json` で確認してください。出力先には新しいディレクトリを指定します。レポートの生成が完了しても、データが欠けていたり、古かったり、不完全だったりすることがあります。レポートコマンドの終了状態はファイルの生成結果を表します。パイプラインでの判定には各チェックの元の終了状態を使います。データが有効とみなされる期間の既定値は 1,800 秒です。`--max-age` で期間を変更でき、`--since` で指定したデプロイ時刻以降の観測に限定できます。コレクターの件数は現在のプロセスの起動以降の累計です。期間ごとの変化は Grafana の時間範囲別パネルで確認してください。

GitLab では、付属の `.pqtls-check` テンプレートを継承するジョブに `PQTLS_REPORTS=1` を設定し、ランナーのイメージに reports オプションをインストールします。HTML、PDF、JSON はジョブの成果物として `pqtls-result/` に保存されます。`PQTLS_EXTRA_EVIDENCE` には、同じデプロイに属する信頼済みのフィクスチャ、ドリフト、コレクターの各ジョブの成果物ディレクトリを指定してください。エンドポイントの証跡はジョブ自身が取得します。テンプレートやレポート例の利用に外部ワークスペースへのメッセージ送信は必要ありません。
