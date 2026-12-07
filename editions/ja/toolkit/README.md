# pytest-pqtls

バージョン 0.8.0 で[ライブダッシュボードとデプロイごとのレポート](visibility/README.md)が追加されました。

バージョン 0.7.0 では[設定可能な再試行、バッチ、ストリーム、永続イベントキュー](execution/README.md)が追加されました。名前付き pytest スイート、デプロイプローブ、ドリフトチェックをインラインで実行するか、ローカルワーカーに送信できます。既存のコマンドも単独で引き続き動作します。

任意の [NGINX ドリフトチェック](nginx/DRIFT.md)は、レビュー済み構成の指紋とディスク上のファイルを比較し、エンドポイントが受け付ける内容も別途検査します。通常のクライアントがハイブリッドをネゴシエートしている間に、必須エンドポイントが黙ってクラシカル接続を許してしまう状態を検出します。既存の Prometheus および任意の Slack アラートに統合できます。

| 確認したいこと | 実行するもの | 得られる証拠 |
| --- | --- | --- |
| アプリの実際の HTTP クライアントは X25519MLKEM768 をネゴシエートできるか | `pq_tls_server` pytest フィクスチャ。クライアントの接続先をその URL にし、一時 CA を信頼させる。 | 完了したテストリクエストのグループと、フィクスチャが検出したハンドシェイク失敗。 |
| デプロイ済み TLS エンドポイントはプローブと何をネゴシエートするか | 同じ wheel をインストールし、`pqtls-check https://your-host` を実行。 | 検証済み TLS 1.3 ハンドシェイク 1 回。プローブは HTTP リクエストを送信しない。 |
| この NGINX デプロイでクライアントは何を使用しているか | HTTPS アクセスログと同じホストで `pqtls-collector` を実行し、`/metrics` をスクレイプする。 | TLS 終端点でネゴシエートされたグループ分類別のリクエスト数。 |

セットアップは[下記のフィクスチャ例](#run-the-demo)、[プローブとテレメトリのガイド](monitoring/README.md)、または[コレクタークイックスタート](collector/README.md)を参照してください。結果の比較、テストスイートの再実行、検証済み制限の確認には[検証ガイド](TESTING.md)を使用します。

<a id="run-the-demo"></a>

## デモを実行

アーカイブを展開し、`pytest-pqtls` ディレクトリで次を実行します。最も簡単な構成は、ハイブリッドグループを利用できる OpenSSL 3.5+ にリンクされた Python 3.15+ です。

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

PowerShell では `.venv\Scripts\Activate.ps1` で環境を有効化します。プラグインは pytest エントリ point で登録されます。ソースからは `python -m pip install .` でもインストールできます。

期待される結果はアップロードの成功と `{'X25519MLKEM768': 1}` です。同じテストで回帰を示すには、POSIX shell で次を実行します。

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

このコマンドは意図的にコード 1 で終了します。アップロードは 200 を返した後、フィクスチャが観測したクラシカルグループを報告します。PowerShell では pytest 実行前に `$env:PQTLS_DEMO_CLASSICAL = "1"` を設定し、実行後に `Remove-Item Env:PQTLS_DEMO_CLASSICAL` で削除します。

## アプリの実際の Python ランタイムを使用

アプリが古い Python バージョンを使う場合は、アプリのテスト環境に wheel をインストールします。ヘルパーには別の対応済みインタープリターを指定します。そのインタープリターで動くのはサーバーだけです。

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

CI ジョブでは `PQTLS_PYTHON` に同じパスを設定できます。Python 3.10+ のアプリインタープリターはプラグインを読み込めますが、肯定デモを通すにはハイブリッドグループに対応する必要があります。非対応ランタイムならアサーションが失敗するのが想定結果です。開発機にヘルパーを用意する方法の一つは `uv python install 3.15` を実行し、`uv python find 3.15` のパスを使うことです。

## 既存テストに追加

アプリで通常使うクライアントと新しい接続を使います。フィクスチャの base URL と一時 CA は、アプリがすでに使っている設定経路から渡します。通常の鍵交換設定は維持してください。この例では既存のクライアント factory がこれらのオプションを受け取るものとします。

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

フィクスチャは任意のパスに対し GET と固定長 POST を受け付け、HTTP/1.x で `200 ok` を返します。クライアントはループバックに直接到達し、フィクスチャ CA を信頼する必要があります。アプリ固有の応答、HTTP/2、chunked アップロードを必要とするテストには拡張が必要です。フィクスチャインスタンスごとに独自のポート、CA、ヘルパー、観測結果を持ちます。各応答後に接続を閉じ、リクエスト body は破棄します。

| 結果 | 意味 |
| --- | --- |
| 成功 | 少なくとも一件のリクエストが完了し、観測されたリクエストを伴う接続がすべて対象ハイブリッドグループをネゴシエートした。アサーションはグループ数を返す。 |
| クラシカルグループを報告 | HTTP リクエストはクラシカル鍵交換で成功した。クライアント TLS ライブラリと設定グループを確認する。 |
| 完了リクエストなし、ハンドシェイクエラー、またはグループ欠落 | フィクスチャに確かな証拠がない。アサーションは理由を示して失敗する。 |
| ヘルパー設定エラー | 選択インタープリター、リンクされた OpenSSL、および利用可能なグループを確認する。 |

これはテストで発生させた接続を測定します。本番ロードバランサーや proxy では別グループをネゴシエートする場合があります。一時 CA は従来型の証明書署名を使用します。本番トラフィック、耐量子署名、他のアプリケーションプロトコルには個別の検査が必要です。

## プロトタイプのテストを再現

pytest と同じ環境に追加テスト依存関係をインストールし、実行します。

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

テスト範囲は urllib と HTTPX、ハイブリッド/クラシカルクライアント、混在接続、リクエストなし、証明書拒否、設定失敗、アサーション後の teardown です。例では通常のクライアント既定値でアップロードします。wheel を再ビルドするには `python -m pip wheel --no-deps . -w dist` を実行します。
