# pytest-pqtls 0.7.0 の敵対的レビュー

**2026 年 12 月 4 日 · 製品レビューとリリース判断**

このツールキットは、管理された試験で NGINX の優先プロファイルと必須プロファイルを区別し、実際のリクエストでハイブリッド鍵交換を観測できます。監督下でのステージング試験導入には適しています。**runner の終了コードまたは fixture のメトリクスだけを本番リリースゲートに使うのは延期してください。** 測定の一部が失敗した後にも、どちらも成功シグナルを出し得ます。以下の 5 件は記載の条件下で影響が大きいものです。優先度の高い対策は証拠処理とプロセス監督に関するものです。暗号プリミティブの変更は提案しません。

本納品物はレビュー済みの正確なリリースです。SHA-256 は `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0` です。別ディレクトリの指定がなければ、`jobs.py:85` のような参照はアーカイブ内の `src/pytest_pqtls/` を指します。記載した対策はすべて提案です。

## レビュー方法

新規の GPT-6.2 Sol agent 4 名（各 extra-high reasoning）に個別の担当を割り当てました。技術レビュー担当 1 名は TLS、fixture、collector、証拠を確認し、もう 1 名は retry、queue、runner のライフサイクル、Prometheus、CI、パッケージングを確認しました。調査担当 2 名は製品を公式標準と実装ガイダンスに独立して照合しました。片方は IETF、IANA、NIST、もう片方は NGINX、OpenSSL、運用手順を担当しました。リードはリリースパス、ソース文書、アーカイブの digest、選択した観測を確認し、同梱テストを再実行して手動ハンドシェイクマトリックスを繰り返しました。これはローカルで再現可能な観測を伴う内部ソフトウェアレビューです。

**優先度の定義。** 高は、運用上重大な影響を伴う誤成功、安全でないファイル置換、または制御されないプロセスです。中は、より限定的な条件における証拠喪失、誤解を招く診断、運用障害です。低は、範囲の限られた検証または状態報告の欠陥です。優先度はデプロイ影響を示し、正式な脆弱性スコアではありません。

## 高優先度の指摘

### H1. 中断された probe がデプロイゲートを通過し得る

**観測。** 検証済みハンドシェイクが完了し、probe が結果を出力した後、メトリクス snapshot を書く前に SIGTERM を受信しました。Linux の子プロセス状態は −15、snapshot はなく、`pqtls-run trigger` は 0 を返しました。リードも独立して同じ結果を観測しました。JSON のネゴシエート済みグループ自体は実際の値でしたが、ジョブ全体の成功判定が誤りでした。キューの処理にも同じ終了ステータスの集約ロジックを使います。この現象を実際に再現したのは直接実行した場合です。`jobs.py:111–125`、`runner.py:56, 79–83` を参照。

**運用者の対応。** 必須チェックでは昇格前にジョブと子プロセスの結果、新鮮な成果物とその識別情報を検証します。シグナルによる終了または必須公開物の欠落は拒否します。**修正基準。** 予期しない終了/シグナルを終了コード 2 の構造化運用エラーに正規化し、元の子プロセス状態と TLS 証拠を保持します。inline と queued の両ジョブで検証します。

### H2. 失敗ハンドシェイクの記録中に fixture が成功をアサートし得る

**観測。** fixture は最初に検証済みハイブリッド要求を 1 件受け、後続の TLS 1.2 試行は拒否されました。helper がエラーを書き込む前に直ちにアサートすると、以前の snapshot を読み取る場合があります。技術レビュー担当は 30 回中 19 回、リードは別の 30 回中 22 回の誤 pass を確認しました。この件数はスケジューリング競合を示しますが、本番頻度へ外挿してはいけません。既存の 2 テストは、アサート前に成功リクエストを追加して順次動作する helper と同期しています。`_server.py:36–46`、`plugin.py:86–110`、`tests/test_fixture.py:52, 131` を参照。

**運用者の対応。** 拒否を意図する試験では、拒否されたクライアントの結果を直接アサートして証拠を保持します。**修正基準。** 開始済みの全操作に明示的 barrier を設け、一貫した snapshot を返します。追加リクエストや任意の sleep を入れず、拒否直後のアサートを試験します。

### H3. xdist worker の喪失で、新鮮かつ全面的にハイブリッドの fixture snapshot ができる

**観測。** ある worker が正常な fixture 観測を報告した後、fixture を含むテストの worker が失われました。pytest は失敗を報告しましたが、保存メトリクスは hybrid 1、classical 0、inconclusive 0 でした。同梱 Prometheus rule はこの組み合わせをハイブリッド確認済みとして受け入れます。controller は teardown report を収集し、何らかの件数を受け取ると exit 1 を許容します。`plugin.py:59–72`、`monitoring/pqtls.rules.yml:9–16` を参照。

**運用者の対応。** TLS snapshot が新鮮でも worker 喪失を不完全な証拠として扱い、メトリクスとともに元の pytest 結果も必須にします。**修正基準。** 不完全な fixture 観測と worker 喪失を明示的に追跡します。クラッシュは inconclusive にし、TLS 観測が完全な無関係の通常テスト失敗とは区別できるようにします。

### H4. メトリクス出力先が include 済み NGINX ポリシーを上書きし得る

**観測。** 書き込み権限があり、drift check のメトリクス先が一時的な有効ポリシー include を指すと、終了コード 0 でその include が Prometheus テキストに置換されました。次回の NGINX 構成テストは失敗しました。checker は主設定と baseline のパスを保護していますが、最後の atomic replace は include ファイルも対象にできます。`drift.py:199–205, 224–229`、`metrics.py:63` を参照。

**運用者の対応。** checker には設定、baseline、信頼入力への読み取り専用アクセスのみを与え、書き込み権限は別の metrics ディレクトリだけに付与します。**修正基準。** 測定前に、設定 include や明示入力を含めて出力先を制限または検証します。拒否された出力先で元の bytes が維持され、有効な metrics ディレクトリは使えることをテストします。

### H5. fixture の deadline 後も TLS helper が残る場合がある

**観測。** 実際の fixture が管理対象の 2 秒 deadline を超えました。runner は `job_deadline` を報告しましたが、helper はローカル接続を受け付け続けました。deadline 処理は直接の pytest プロセスを終了し、helper の cleanup は通常 pytest 内で実行されます。繰り返すと listener、プロセス、一時データが残り得ます。`jobs.py:84–88`、`plugin.py:136, 157–164`、`_server.py:98` を参照。

**運用者の対応。** 各管理対象 fixture job を寿命制限付きのプロセススコープまたはコンテナで動かし、終了時にスコープ全体を清掃します。**修正基準。** 対応 OS で子プロセスを監督して timeout 後に回収し、helper、待受ポート、一時認証情報が消えたことを確認します。

## その他の指摘

| 優先度と場所 | 証拠と影響 | 修正および回帰基準 |
|---|---|---|
| 中。無人監視では高となり得る · `collector/src/follow.rs:22–30, 110–122` | ローテーション中、置換 FIFO が通常ファイル検査前の log open をブロック。通常ファイル復帰後も 2 件の記録が数えられず、source health は 1 のまま。 | nonblocking open、開いたファイル種別の検査、最終 poll 成功からの時間を追跡。複数 poll で healthy file → FIFO → healthy file を試験。修正までログ鮮度を別途監視。 |
| 中 · `jobs.py:85–86`, `runner.py:79–80` | 完了テストが非 UTF-8 byte を 1 個出力。worker の厳格デコードが保存前に失敗し、job は running のままで復旧時に副作用を再実行し得る。 | 明確なデコード方針で byte を取得し、必要なら job 終端エラーを保存。binary 出力テストと queued 後続 job は 1 回で完了すること。 |
| 中 · `runner.py:34–37`, `jobqueue.py:70–74` | retained event は route 削除後の replay で duplicate ACK ではなく未設定 type エラーを返した。 | 新規 event の route 解決前に transaction 内で envelope を検証し、保持 ID/type を検索。route 変更と type conflict を試験。 |
| 中 · `jobs.py:91–109`, `plugin.py:175–176` | helper 起動の一時失敗は回復。既定 pytest capture では管理結果に retry 診断なし。同じ試験で capture を無効にすると表示された。 | pytest 出力 capture と独立して構造化診断を保持。capture 有/無で同一 retry warning と verdict を試験。 |
| 中 · `monitoring/pqtls.rules.yml:9–30` | 最後の hybrid 実行から 24 時間 10 分後に高 severity regression を報告。再評価により記録上の hybrid 状態が新しいように見え、約束された 24 時間境界が想定 warning を置き換えた。 | 実際の検証済み run 完了時刻を履歴 query に渡す。scrape 継続中に 24 時間の直前/直後を試験。 |
| 中 · `drift.py:74, 94–101` | resolver は先頭アドレスのみを使用。IPv4 専用 listener が正常でも、最初の IPv6 応答で drift が inconclusive となり、固定 IPv4 check は一致した。 | 承認済みの別アドレスを評価するか、到達可能なアドレスを選びすべての offer で保持。未試験経路を記録し証明書/ポリシー失敗を可視化。 |
| 低 · `probe.py:26, 63` | 非常に大きい有限 socket timeout が検証を通過して未捕捉 overflow。JSON なし、通常 enforcement の classical TLS と同じ 1 を返す。 | 接続前に OS がサポートする範囲を検証。過大値は無効入力として 2 を返す。 |
| 低 · `ci/gitlab-pqtls.yml:16–24` | 無効入力かつ snapshot なしでは probe が 2、CI template が 1 を返した。pipeline は失敗したが理由コードが曖昧。 | probe error を保持するか、公開物欠落を運用失敗として明確に分類。artifact 欠落を試験。 |

## 公式ガイダンスとの整合性

| 製品の主張・前提 | レビュー結果 | 利用上の影響 |
|---|---|---|
| 対象は標準化されたハイブリッドグループ。 | 整合。RFC 10024 は ECDHE/ML-KEM TLS 1.3 グループ 3 種を定義し、collector のグループ ID は IANA と一致。 | probe、fixture、strict profile は X25519MLKEM768 が中心。collector は他 2 種も計数するため、dashboard で区別を保つ。[RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| 優先ポリシーは最初に従来型 share を送ったクライアントを更新する。 | 試験ビルドと offer では整合。slash 区切りの先頭 tuple は hybrid をネゴシエート。hybrid を先頭にした平坦な colon list は同じ対照で X25519 を選択。 | crypto library または listener の変更後に広告 group/初期 share の組を試験。[OpenSSL group preferences](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| TLS 1.2 offer の拒否はバージョン無効化を証明する。 | 一般化には不十分。TLS 1.2 有効でも ECDHE パラメーター非互換の変更済み listener は拒否した。正確なリリース結果は disk drift、runtime match。 | runtime match はサンプル offer の結果として読む。有効な listener 設定でバージョン無効を裏付ける。[NGINX HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| strict 設定は session reuse を防ぐ。 | strict ローカル試験では新規/保存済み session とも新規 handshake を生成。TLS 1.3 ticket message は出現。prefer 対照は再開した。 | 変更前後の New/Reused を確認し、ticket 発行の表現を限定。[OpenSSL ticket behavior](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| access log から本番の hybrid 使用状況が分かる。 | 観測経路上の記録済み HTTP request を測る。複数 request が 1 接続を共有でき、拒否 handshake は 0 件の場合がある。`collector/src/metrics.rs:26–37` は protocol/group の組を信頼し、TLS 1.3 より前の不整合レコードが hybrid ID を持つ場合も計数する。 | 分母を定義し unknown、invalid、鮮度、独立成功シグナルを監視。不可能な組み合わせの整合性検査を追加。[NGINX logging](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| group check 成功は広範な PQ 移行または準拠を証明する。 | 鍵確立の特定観測に過ぎない。認証、PQ 署名、module validation、データ棚卸し、他の終端点、組織ポリシーには追加証拠が必要。 | サービス責任者、経路、ビルド、データ範囲に結果を対応付ける。手順は論文を別途利用。[NIST transition guidance](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## 基準検証とリリース境界

- **Python テスト 85 件を 2 回通過**。Python 3.15.2 と、独立した 3.15.2 helper を使う Python 3.12.16 で実行。Rust unit test 7 件通過。実行可能 smoke test では両 NGINX log 構成が 100 request を計数。ネイティブ NGINX drift test、Prometheus rule 2 組、ローカル Slack 互換 receiver への Alertmanager firing/recovery も成功。
- clean database の stress test は 10 ラウンドそれぞれ 8 件の同時 submit のうち 1 件を受け入れ、残り 7 件を duplicate と確認。公開されている DB ごとに worker 1 つの制限と上限付き crash replay は重要なデプロイ制約。
- 同梱 NGINX policy test と独立 OpenSSL matrix は loopback で成功。本番 throughput/tail latency、対象 service discovery の変更、異種 client/replica、QUIC などは未検証。本地 Slack receiver で確認したのはその環境のメッセージ形式/route。
- **オープンソース公開には責任者の判断が必要。** 51 エントリーの ZIP に source、wheel、Linux x86-64 collector、文書が含まれる。top-level LICENSE がなく Python/Rust manifest にも license 宣言がない。open source と宣伝する前に再配布条件を決め、該当する文面と metadata を追加する。[Open Source Definition](https://opensource.org/osd)
- **リリース昇格。** まず H1–H5 を解消し、同梱 suite と併せて受け入れ試験を再実行。その後、実アプリ client、read-only 設定入力、レプリカごとの ID、測定済み rollback を用いて staging。無人 alert source に使う前に collector の鮮度制約を文書化。本番 performance と enforcement pair の hosted CI 実行は別途検証が必要。
