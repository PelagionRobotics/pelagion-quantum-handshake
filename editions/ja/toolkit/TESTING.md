# TLS ツールキット検証ガイド · 0.8.0

## 3 種類の測定の読み方

| ツール | 観測元 | 肯定結果の意味 | 確認できない例 |
| --- | --- | --- | --- |
| `pq_tls_server` | 一時ループバックサーバーで完了した GET または固定長 POST のサーバー側グループ。 | 1 件以上の要求が完了し、観測されたグループがすべて X25519MLKEM768 で、フィクスチャがハンドシェイクエラーを記録しなかった。 | 本番 CDN がそのグループを使うか。 |
| `pqtls-check` | プローブが開始する、証明書とホスト名を検証した TLS 1.3 ハンドシェイク 1 回。 | そのネットワーク経路で、エンドポイントがプローブの提示するグループから X25519MLKEM768 を選択した。 | アプリのクライアントも同じ提示するグループを出すか、HTTP リクエストが成功するか。 |
| `pqtls-collector` | NGINX TLS 終端点の専用アクセスログ記録。 | `hybrid` の各増分は、記録されたグループがコレクターのハイブリッド allowlist と一致した HTTPS リクエスト 1 件を表す。 | 一意のクライアント数やハンドシェイク数、未観測 CDN 経路のトラフィック。 |

**例:** フィクスチャとプローブは両方ともハイブリッドを報告する一方、コレクターが従来型リクエストを数える場合があります。両テストにはハイブリッド対応クライアントを使っています。同じ終端点に到達する他クライアントは X25519 をネゴシエートすることがあります。測定が矛盾していると判断する前に、観測対象のネットワーク区間とクライアント母集団を確認してください。

フィクスチャとプローブは X25519MLKEM768 を対象とします。コレクターはさらに SecP256r1MLKEM768 と SecP384r1MLKEM1024、および3つのハイブリッドグループそれぞれの hex ID を認識します。証拠不足は Python ツールでは `inconclusive` のまま見え、コレクターではログの内容に応じて別個の `missing`、`unknown`、不正レコード指標になります。

## 再現可能なケース

| コンポーネントとケース | 期待される証拠 | 検証方法 |
| --- | --- | --- |
| フィクスチャ: query 付き GET、空 POST、140,000 バイト POST | 各ケースで新しい接続 2 本からハイブリッド観測が 2 件。大きな body は複数回読み込まれる。 | アプリ HTTP クライアント → 実際のループバック TLS ヘルパー。 |
| フィクスチャ: HTTP 拒否 | PUT と chunked アップロードは 501、負の Content-Length は 400。いずれも完了リクエスト証拠なし。その後の有効アップロードは 1 件を計上。 | 標準ライブラリ HTTPS クライアントとヘルパー。 |
| フィクスチャ: TLS 失敗またはアイドル状態 | TLS 1.2 専用クライアントはハンドシェイクエラーを残す。HTTP リクエストなしの成功ハンドシェイクはグループ観測を増やさない。アイドル状態フィクスチャの pytest セッションは inconclusive を出力。 | 実 TLS、および個別 pytest 実行とメトリクスファイル確認。 |
| フィクスチャ: グループ混在と並列クライアント | HTTP 成功と従来型グループ、ハイブリッドアサーション失敗が同時に起こり得る。並列ワーカーの観測は一度だけ集計。 | 既存の urllib/HTTPX と pytest-xdist 回帰テスト。 |
| プローブ: 従来型サーバー | 既定モードは従来型 JSON を出力し 0 で終了。enforcement は同じ観測を出力し 1 で終了。URL にパスがあっても検証済みプローブは HTTP バイトを送信しない。 | ローカル TLS サーバーに対する CLI subprocess。 |
| プローブ: ホスト名違い、信頼されないチェーン、TLS 1.2 専用サーバー | 名前違いと未信頼チェーンは `certificate_verification`、TLS version 不一致は `tls_handshake`。enforcement は 2 で終了。 | ローカル証明書、実 TLS ハンドシェイク、メトリクスファイル確認。 |
| プローブ: 拒否、停止した TLS、CA ファイル欠落 | それぞれ `connection_error`、`timeout`、`local_tls_configuration` を報告。スナップショットは inconclusive 1 件と肯定測定 0 件。 | 確保済ループバックポート、応答しないローカルリスナー、または存在しない CA ファイル。 |
| プローブ: 不正引数 | 不正 URL、URL 内認証情報、不正ポート、正でない/有限でないタイムアウト、不正 metric ラベルは接続前に失敗。既存スナップショットは保持される。 | 接続 sentinel を使った CLI parser。 |
| プローブ: DNS、IPv6 URL parse、旧インタープリター | resolver 失敗は `dns`。括弧付き IPv6 URL は期待 host/port を通過。グループ検査の欠如は `unsupported_runtime`。 | 再現性のある resolver と接続 stub。Python 3.12 でも実際のランタイム能力検査を実行。今回 IPv6 ネットワークは対象外。 |
| コレクター: 取得元 lifecycle | 既定で新しい行を追跡。`--from-start` で再実行。再起動でカウンターをリセット。起動後に作成されたログを読み、ローテーション中の旧ログへの遅延書き込みも drain。 | リリース実行ファイル、実際の一時ファイル、HTTP スクレイプ。 |
| コレクター: parse とラベル | 代表バイト stream をあらゆる境界位置で分割しても総数は同じ。512 バイトレコードは受理、513 バイトは invalid を一度増加させ、次の正しい行は計数。unknown 値は一つの series に留まる。 | 不正レコードと不正 UTF-8 を含む Rust unit テスト。 |
| コレクター: 実 NGINX | 各ログ preset（unbuffered、buffered）でハイブリッド 1 件、従来型 99 件。うち従来型 98 件は同じ TLS socket。buffered 数は NGINX 動作中にフラッシュ後確認。HTTP 平文リクエストとハンドシェイクのみの接続はこの構成で 0 件。 | NGINX、OpenSSL、標準 HTTPS クライアント、同梱 executable への HTTP スクレイプ。 |
| アラートルール | 従来型比率ちょうど 5% では発火条件未満。missing のみのトラフィックは証拠アラートを発火可能。不正レコードアラートは発火後に回復。quiet トラフィック、スクレイプ失敗、古いスナップショット、regression も検査。 | synthetic time series を使う `promtool` による両 Prometheus ルールスイート。 |

## エンドポイント強制を検証

2 つの任意 NGINX プロファイルにはループバック統合スイートがあります。RSA と ECDSA P-256 証明書の双方で、ハイブリッド専用クライアントと、最初は従来型 key 割合を送るがハイブリッドを広告するクライアントが X25519MLKEM768 をネゴシエートしました。preferred プロファイルはテストリスナー上で TLS 1.3 従来型専用クライアントと TLS 1.2 クライアントも処理しました。required プロファイルは handler に HTTP リクエストが届く前に両方を拒否しました。互換性と rollout の詳細は[ポリシーガイド](nginx/README.md)を参照してください。

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## ディスクと実行時のドリフトを検証

wheel をインストールし、グループ認識可能な Python を備えた環境から `python nginx/test_drift.py --nginx /usr/sbin/nginx` を実行します。テストは required エンドポイントから開始し、include されたポリシーを prefer ハイブリッドに編集して再読み込みし、再度再読み込みする前に strict ファイルを戻して、ディスクと実行時結果の各組合せを確認します。preferred ベースライン、読めない/不正な証拠、未信頼証明書ケース、次元ごとの export メトリクスも検査します。[結果の解釈](nginx/DRIFT.md)

## Slack 配信をローカルで検証

[Slack 統合 smoke テスト](monitoring/slack/README.md#verify-locally)は Alertmanager 標準 Slack 受信側とウェブフックのループバック代替を使用します。テストは Slack 通知の発火 4 件と解決 4 件、および既存受信側への個別配信を期待します。無関係な control アラートは既存受信側のみに届きます。

## スイートを実行

リリースを解凍し、`pytest-pqtls` ディレクトリで始めます。次のコマンドは POSIX shell と OpenSSL 3.5+ にリンクされハイブリッド対応の Python 3.15+ を前提とします。テスト dependency のインストールにはネットワークが必要な場合があります。TLS 検証テストはループバックを使います。

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

古いアプリインタープリターをテストするには、別の Python 3.12 環境に同じ wheel とテスト extras をインストールします。pytest は `--pqtls-python=/absolute/path/to/the/3.15/python` を指定して実行します。クライアントは引き続き Python 3.12 と独自 TLS stack を使います。肯定的ハイブリッドケースには対応 TLS ライブラリが必要です。

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

smoke harness にはループバック可能なホスト、OpenSSL CLI、およびハイブリッドグループに対応する NGINX HTTP SSL ビルドが必要です。file-following ケースのみ実行するには `--nginx` を省略します。他の Unix architecture では `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` で取得元ビルドし、`collector/target/release/pqtls-collector` を実行ファイルに指定します。

## 検証範囲

Python スイートは再試行上限、証拠保持、stream/batch 出力、transactional queue admission、イベント識別情報、restart 復旧、ジョブ deadline も対象とします。コレクター executable スイートは設定可能な取得元再試行 limit を検査します。[実行ガイド](execution/README.md)を参照してください。

リリース実行環境は x86-64 Linux、Python 3.15.2 と別の 3.15.2 ヘルパーを使う Python 3.12.16、OpenSSL 3.5.9、NGINX 1.26.3、Rust 1.85.1、promtool 2.53.3 です。スイートはこれらの構成での動作を検証します。本番 throughput、logging overhead、HTTP/2・HTTP/3 トラフィック、他の TLS 終端装置は別途測定が必要です。
