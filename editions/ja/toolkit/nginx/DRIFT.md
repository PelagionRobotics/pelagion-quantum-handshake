# 構成と実行時ポリシードリフトの検出

デプロイ済み NGINX リスナーが承認済み TLS ポリシーに従っているか確認するには `pqtls-drift` を使います。ハイブリッドネゴシエーションは preferred/required のどちらのプロファイルでも成功する場合があります。このチェックは NGINX ファイルと承認済みフィンガープリントを比較し、従来型のみ提示するグループも含む新しい TLS 接続で稼働エンドポイントをテストします。HTTP リクエストは送らず、NGINX の再読み込みやポリシー修正も行いません。

## ベースラインを一度承認

checker にツールキット wheel をインストールし、ハイブリッド対応 OpenSSL 3.5+ に link された Python 3.15+ で実行時テストを実施します。checker にはデプロイ検証時と同じ NGINX executable、main 設定、prefix、permission、filesystem view が必要です。custom prefix のインスタンスには `--prefix` を指定します。担当リスナーの HTTPS オリジンを選択します。

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

レビュー済みの正常デプロイ、または同じパスにマウントされた等価ビルドから candidate を作ります。意図するポリシー、エンドポイント、digest を確認します。その正常リスナーに対してチェックを実行し、承認した JSON を version control または read-only デプロイ成果物に保存します。承認ファイルの置換は別途 operator が行います。定期チェックは承認ファイルを読み取るだけです。意図的に変更する際は、新 candidate を確認してから承認します。

JSON にはオリジン、期待プロファイル、schema version、成功した `nginx -T` 出力全体の SHA-256 が含まれます。設定 dump は含まれません。フィンガープリントは main/included 設定の text、filename、順序を含みます。comment や無関係な NGINX ディレクティブの編集もディスクドリフトとして検出されます。参照 certificate/key の内容、外部環境、別のプロセス startup flag はフィンガープリント対象外です。設定不在または不正時はディスク結果が inconclusive になります。[NGINX command-line reference](https://nginx.org/en/docs/switches.html)

## デプロイ後および定期的に実行

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

private trust root には `--ca-file /path/to/private-ca.pem` を追加します。特定 replica は `--connect-ip 192.0.2.10` を追加して確認します。クライアントは引き続き承認済オリジンのホスト名を SNI と証明書検証に使用します。各 run は各提示するグループ用に一つの宛先 IP を選びますが、load balancer が TCP 接続ごとに異なる backend を選ぶ場合があります。replica ごとに保証するには各関連 backend を直接指定し、metric 識別情報とファイルを個別にします。パスは検査対象リスナーで TLS を終端する必要があります。

| ディスク | 実行時 | 解釈 |
| --- | --- | --- |
| match | match | ディスクフィンガープリントが一致し、sampled ハンドシェイクは期待どおり。 |
| ドリフト | match | ファイルが変更済み。再読み込み待ち編集、無関係な編集、プローブ外の挙動などが考えられる。 |
| ドリフト | ドリフト | ファイルが変わり、sampled ハンドシェイクが宣言ポリシーと矛盾。 |
| match | ドリフト | ファイルはベースラインに一致するが接続エンドポイントの挙動は異なる。loaded ワーカー、rollout 状態、実際の TLS termination point を確認。 |
| inconclusive | any | ディスクチェックが設定を読み取れない/検証できない。ベースラインが読める場合実行時証拠は引き続き利用可能。 |
| any | inconclusive | 接続、trust、実行時 capability 失敗などによりプローブに信頼できる結果がない。 |

JSON は overall result、独立した disk/runtime result、利用可能な提示するグループ別証拠を含みます。exit 0 は両チェックの一致、1 は少なくとも一つの確定差異、2 は証拠不足または invocation 不正です。一方で差異が確定し、他方が inconclusive の場合は差異を優先します。

### 実行時テストが確認するもの

両プロファイルに対し、ハイブリッドを広告しつつ最初に従来型 key 割合を送る検証済 TLS 1.3 クライアントを実行します。期待値は X25519MLKEM768 の選択です。また両方に X25519、P-256、P-384 を提示するグループする従来型のみ TLS 1.3 クライアントを実行します。preferred エンドポイントは接続を処理すべきで、required エンドポイントは拒否するべきです。required プロファイルには TLS 1.2 の試行も行います。そのエンドポイントで検証済み classical/TLS 1.2 接続が成功すれば、ポリシー mismatch の直接証拠です。

予想される拒否に対して checker は接続経路からの特定 TLS handshake-failure または protocol-version アラートを受け入れます。pass には検証済み positive control も必要です。タイムアウト、DNS 失敗、接続 close、証明書検証失敗は証拠不足です。TLS 拒否だけでは拒否側の peer を認証できず、正確にどのディレクティブが拒否したかも分かりません。結果はこれらの提示するグループを使った新規 full ハンドシェイクに適用されます。全グループ組合せ、セッション resumption、application-layer 挙動を網羅するものではありません。

## アラートと復旧

既存ランナーで、たとえば 10 分ごとにチェックを schedule し、Prometheus に `monitoring/pqtls.rules.yml` をロードします。missing-run アラートを使う場合、既存一覧で期待 service/environment の `check: policy_drift` を登録します。同梱スナップショット freshness 時間枠は 30 分です。fixture/endpoint プローブとは別のメトリクスファイルを使います。

- `PQTLSPolicyDrift` は新鮮なチェックで不一致が確定したときに発火し、`dimension="disk"` または `dimension="runtime"` を付けます。
- `PQTLSPolicyDriftInconclusive` はその dimension の新鮮なチェックに証拠がないことを報告します。
- `PQTLSCheckMissing` は新鮮なスナップショットを作らなくなった登録済みチェックを対象とします。

[任意の Slack ルート](../monitoring/slack/README.md)は新しいアラート名に対応します。upgrade 時は Prometheus ルールと Slack fragment の両方を更新してください。一致する新しい run で該当 dimension のドリフト状態が解除されます。復旧通知とともに freshness/inconclusive アラートも確認します。

デプロイ後の edit/reload/revert/recovery sequence の再現には、互換インタープリターに wheel をインストールし、ツールキット root から `python nginx/test_drift.py --nginx /usr/sbin/nginx` を実行します。テストが変更するのは一時的なローカル NGINX インスタンスのみです。
