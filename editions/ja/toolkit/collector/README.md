# pqtls-collector 0.8.0

NGINX が HTTPS リクエストについて記録する鍵交換グループを観測する、スタンドアロンの Rust 実行ファイルです。専用のローカルファイルを追尾し、Prometheus 指標を HTTP で提供します。Python フィクスチャとデプロイプローブは個別にインストールできます。

## Linux ホストで実行

展開したツールキットのルートから、glibc 2.34+ と libgcc_s を備えた x86-64 Linux では `bin/linux-x86_64/pqtls-collector` を使用します。unzip utility が実行ビットを除去した場合は `chmod +x bin/linux-x86_64/pqtls-collector` を実行します。他の Unix 対象では Rust 1.70+ で crate をローカルビルドします。

1. `collector/examples/nginx-http.conf` と隣接する `log-modes/` ディレクトリを `/etc/nginx/pqtls/`（または任意の設定ディレクトリ）にコピーします。NGINX `http` block に次を追加します。

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   測定対象の各 HTTPS サーバーで、通常のアクセスログに加えてモード include を**一つ**追加します。既定設定は次のとおりです。

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   buffering を有効にするには、その行の `unbuffered.conf` を `buffered.conf` に置き換えます。同じ TLS ログパスに書き込むすべてのサーバーで同一モードを使用します。既存環境では専用 TLS `access_log` ディレクティブに `buffer=4k flush=1s` を追加しても buffering を有効にできます。そのログ用ディレクティブは一つに保ちます。

   | モード | コレクターが各レコードを読み取れる時点 |
   | --- | --- |
   | Unbuffered（既定） | NGINX がリクエストレコードを書き込み、コレクターが次にファイルを読み取った時点。 |
   | Buffered（任意） | NGINX が 4 KiB buffer をフラッシュした後。低トラフィックでは次のコレクターポーリングまで約 1 秒遅れることがあります。トラフィックが多い場合はより早く buffer が埋まります。ワーカーの異常終了で未フラッシュレコードが失われることがあります。 |

   元に戻すには `unbuffered.conf` を選択（または buffering parameter 2 つを削除）し、手順 2 のように検証して再読み込みします。両モードは同じパス、コレクターコマンド、Prometheus カウンターを使います。

   サーバーが親からアクセスログを継承している場合、継承ディレクティブをサーバーに再記述するか、親 level でコレクターログを追加します。location level のアクセスログ override も確認します。NGINX writer とコレクター reader は同じファイルを指す必要があります。ローテーション後も reader が置換ファイルを見られるよう、container ではログディレクトリをマウントします。

2. `nginx -t` を実行し、通常のデプロイプロセスで NGINX を再読み込みします。NGINX 1.21.5+ と OpenSSL 3.0+ はネゴシエート済みグループ変数をサポートします。実際のハイブリッドネゴシエーションにはクライアントと終端装置の両方がそのグループに対応する必要があります。同梱リアルタイムテストは NGINX 1.26.3 と OpenSSL 3.5.9 で実施しました。
3. ログの読み取り権限を持つ user としてコレクターを起動します。

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. HTTPS リクエストを送り、別の terminal で結果を確認します。

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` は直近ポーリング時にファイルがアクセス可能だったことを表します。有効なサンプルの例は `pqtls_live_requests_total{class="hybrid"} 1` です。Prometheus はコレクターディレクトリの `examples/prometheus.yml` で接続します。既定リスナーはローカルスクレイプを受け付けます。remote スクレイプには信頼できる monitoring network 上で `--listen PRIVATE_IP:9469` を使用します。エンドポイントは認証なしの平文 HTTP を提供します。

## 計数対象

完了したアクセスログエントリごとにリクエストカウンターが 1 増えます。接続 reuse と HTTP/2 multiplexing により、1 回のハンドシェイクから複数エントリが生成されることがあります。失敗したハンドシェイクとアクセスログエントリを生成しない TLS トラフィックはこの指標の対象外です。専用ログの対象を、関心のあるクライアントを処理する TLS 終端装置に限定します。CDN が public TLS を終端する場合、オリジン側コレクターが観測するのはオリジン側接続です。

| 指標または class | 意味 |
| --- | --- |
| `hybrid` | X25519MLKEM768、SecP256r1MLKEM768、SecP384r1MLKEM1024 の許可リスト。名前または割当済み TLS hex ID による照合。 |
| `classical` | 一般的な alias と TLS hex ID を含む、X25519、X448、NIST P-256/P-384/P-521、FFDHE グループの許可リスト。 |
| `missing` | ログに空のグループまたは NGINX の missing-value marker が含まれる。 |
| `unknown` | グループ field の値が上記リストにない。他のハイブリッド、実験用、単独 PQ グループは mapping が追加されるまでここに含まれる。 |
| `pqtls_live_invalid_records_total` | 想定外 schema、無効 encoding、または 512 バイト超過の完全な行数。 |
| `pqtls_live_log_source_up` | 直近ポーリング時点の file-follow 健全性。取得元欠落または読み取り不能時は 0。 |

専用 format は `pqtls1|$ssl_protocol|$ssl_curve` です。クライアント address、URL、リクエスト本文、user 指定ラベルは含みません。NGINX はネゴシエートしたグループを名前または十六進数で記録できます。複数形の `$ssl_curves` 変数はクライアントが提示したグループを表します。[NGINX SSL variables](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## アラートと運用上の制限

[任意の Slack 統合](../monitoring/slack/README.md)では実際のトラフィックとコレクター稼働状況アラートを Alertmanager 経由で配信します。

サンプルポリシーは、分類済みリクエストに占める従来型の割合が 5% を超えた状態が 5 分間続き、かつ直近 10 分間の分類済みリクエストが 100 件以上のときアラートを発します。別ルールがグループ観測データの欠落を追跡します。threshold はデプロイ設定として扱ってください。ログが読み取り可能な完全アイドル状態エンドポイントではグループ割合アラートは出ません。アイドル状態中の独立した signal が必要ならツールキットの active デプロイプローブを使用します。

コレクターはアイドル状態ファイルを 100 ms ごとにポーリングし、固定 series set を公開します。NGINX ログを追加すると、記録されたリクエストごとに format 済みレコードと I/O が一つ追加されます。throughput と proxy への影響は実 workload で benchmark が必要です。

rename-and-create ローテーションでは新ファイルを再度開くよう NGINX を設定します。コレクターは旧ファイルを drain し、5 秒間アイドル状態になるか次のローテーションが起きるまで直前の inode を監視して遅延書き込みを受け取ります。この方式を推奨します。ポーリング間に完了する truncate-and-regrow は copytruncate でバイトを読み飛ばす可能性があります。起動時の既定位置は既存ログの末尾です。カウンターはメモリ内にあり、プロセス再起動でリセットされます。停止中に書かれたエントリは取りこぼす場合があります。明示的な再実行には `--from-start` を使い、現在のファイルをバイト 0 から読みます。再実行メトリクスはリアルタイムスクレイプと分けてください。

## ビルドと検査の再現

`collector` ディレクトリから Rust ビルドと unit テストを実行します。third-party crate は不要です。

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

NGINX テストは同じコレクター binary で同梱の両ログモードを実行します。各モードでハイブリッド HTTPS リクエスト 1 件と従来型 HTTPS リクエスト 99 件（うち 98 件は一つの keep-alive 接続）を送ります。plain HTTP と HTTP を送信しない TLS 接続も試します。NGINX 稼働中に全件数を待つため buffered preset では timed フラッシュを検査します。このテストには NGINX と OpenSSL CLI の両方が X25519MLKEM768 に対応している必要があります。

エンドポイントに接続できるのにリクエスト count がすべて 0 の場合、ファイル稼働状況 gauge を確認し、コレクター起動後に HTTPS リクエストを送り、該当 NGINX サーバーまたは location が専用ログを出しているか確認します。検証構成ではハンドシェイクのみのプローブはリクエストサンプルを生成しません。起動、再実行、アラートのケースは[検証ガイド](../TESTING.md)を参照してください。

### ログの取得元再試行を設定

単一試行には `--max-retries 0`、有界な復旧時間には `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` を使用します。再試行数を省略すると継続的に回復を試みます。ポーリング成功で連続失敗数をリセットします。アイドル状態 polling 間隔は `--poll-ms` で変更します。再試行上限を使い切ってもメトリクスリスナーは利用可能なままで、取得元の稼働状況は 0 になります。ログの取得元を修復後コレクターを再起動します。[再試行と配信の設定](../execution/README.md)
