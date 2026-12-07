# NGINX HTTPS エンドポイントでハイブリッド鍵交換を有効化

サービス owner は TLS を終端する NGINX インスタンスを設定して、新しい接続のネゴシエーションを変更できます。アプリケーションの実装言語は問いません。public TLS が CDN または managed load balancer で終端する場合、client-facing 接続を変更するにはそのサービスを設定します。NGINX オリジンプロファイルはそのオリジンに到達する接続のみを対象とします。

以下 2 つの任意プロファイルは OpenSSL の TLS 実装を使います。コレクターはいずれかと併用しても単独で動作します。

| エンドポイントポリシー | ハイブリッド対応 TLS 1.3 クライアント | 従来型のみのクライアント |
| --- | --- | --- |
| [ハイブリッドを優先](policies/prefer-hybrid.conf) | クライアントが広告していれば、full ハンドシェイクで X25519MLKEM768 を優先。クライアントが最初に従来型 key 割合のみ送った場合、再試行によりハンドシェイク round trip が 1 回増えることがある。 | エンドポイントの protocol、証明書、cipher ポリシーに応じて、許可された従来型グループ（X25519、P-256、P-384）で接続可能。 |
| [ハイブリッドを必須](policies/require-hybrid.conf) | TLS 1.3 と X25519MLKEM768 が必須です。このプロファイルはステートレスチケット、セッションキャッシュ、早期データを無効にします。検証したリスナーは引き続きチケットメッセージを送信し、セッション再開を試すと毎回新たなフルハンドシェイクが行われました。HTTP keep-alive を使えば、同じ接続で複数のリクエストを送れます。 | HTTP より前に TLS ハンドシェイクが失敗。TLS 1.2 クライアントと、他のハイブリッドグループのみをサポートするクライアントも対象。 |

**Public API** では、staging で優先ポリシーから始めます。SDK、稼働確認、ゲートウェイをクライアント互換性テストに含めます。このプロファイルは fallback グループ list を明示するため、他のグループに依存するクライアントを確認してください。**管理されたクライアント fleet を持つ internal API** では、クライアントを検証した後に必須ポリシーを使います。graceful 再読み込み後も既存接続は継続できます。

## プロファイルを一つ適用

1. X25519MLKEM768 をサポートする OpenSSL 3.5+ に link された NGINX HTTP SSL ビルドを使用します。`nginx -V` で確認してください。別途インストールされた openssl コマンドは異なる TLS ライブラリを使用する場合があります。同梱テストは実際の NGINX binary を検査します。
2. `nginx/policies/` の選択ファイルをデプロイ管理下のディレクトリ（例 `/etc/nginx/pqtls/policies/`）にコピーします。HTTPS `server` block に include を一つ加えます。例:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   強制するには `require-hybrid.conf` を選びます。同じ設定 level の重複 TLS ディレクティブを統合し、各ディレクティブが一度だけ現れるようにします。継承された `ssl_conf_command` にグループポリシーと競合する設定がないか確認します。必須プロファイルには専用 TLS リスナーを使うか、default サーバーを含め共有する全 virtual ホストを設定してテストします。意図しない平文経路や別 ingress 経路からアプリケーションに到達できないことを確認します。
3. `nginx -t` で検証し、通常のデプロイプロセスで再読み込みして新規接続をテストします。rollback するには以前のディレクティブを戻し、検証と再読み込みを繰り返します。同梱プロファイルは既定で無効です。

## デプロイ済みポリシーを検証

適切な trust root を指定し `pqtls-check https://your-host --require-hybrid` を実行して、そのクライアントパスでハイブリッドハンドシェイクが成功することを確認します。この positive チェックは両プロファイルで成功し得ます。厳格な強制を検証するには従来型のみクライアントも試します。positive/negative チェックでは同じホスト名、証明書検証、network パスを使い、strict エンドポイントで TLS ハンドシェイクが拒否されることを確認します。DNS 失敗、TCP refusal、証明書エラーは別の結果です。

コレクターは完了してログに記録されたリクエストのグループを報告します。検証済み構成では HTTP 前に拒否されたハンドシェイクはアクセスログレコードを生成しません。拒否クライアント数が必要なら終端装置の handshake-level telemetry を使います。どちらのプロファイルも post-quantum 証明書 signature や application-layer protection を提供しません。通常のデプロイと同じく証明書チェーン、authentication、authorization を維持してください。

## 後日のポリシー変更を検出

[ディスクと実行時のドリフトチェック](DRIFT.md)でレビュー済ベースラインと稼働エンドポイントの実際の挙動を比較します。

## ローカルテストを再現

ツールキット root から、group-aware Python 3.15+、OpenSSL 3.5+ CLI、互換 NGINX を使って実行します。

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

各同梱設定を検証し、ループバック上の隔離 NGINX を RSA および ECDSA P-256 テスト証明書で実行します。ホスト名と証明書 trust、クライアント側ネゴシエーショングループ、HTTP handler に到達したリクエストを確認します。hybrid-only クライアント、ハイブリッドを広告するが最初は従来型 key 割合のみ送るクライアント、従来型のみ TLS 1.3 クライアント、TLS 1.2 クライアントを網羅します。これらは full ハンドシェイクの検査です。本番 performance、他 TLS 終端装置、QUIC は別途測定が必要です。

[OpenSSL グループ preference](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS configuration](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX virtual サーバー selection](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
