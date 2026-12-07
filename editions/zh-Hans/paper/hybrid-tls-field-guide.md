# 在运行中的服务中验证混合 TLS

**面向平台工程师和服务负责人的实践研究论文**  
2026 年 12 月 4 日 · 标准与实施指南 · 独立于任何监控工具包

## 摘要

服务可以与现代客户端协商混合组，同时仍接受仅支持经典密钥交换的客户端。本文说明运维人员如何通过经批准的配置、已验证的正向握手、仅经典组的对照测试以及请求级观测来区分这些策略。我们将主要标准和实现手册与 NGINX 1.26.3、OpenSSL 3.5.9 上的 loopback 测试进行了比较。两种策略均通过正向检查；在这两种配置的对照测试中，只有严格监听器拒绝了仅提供经典组的 TLS 1.3 连接。另一项实验显示，即使把混合组放在扁平组列表首位，也仍可能协商出经典组。可执行的操作流程需要 NGINX、OpenSSL 和 shell。

### 标准确立的内容

| 机构 | 确立的内容 | 留给运维人员的决策 |
|---|---|---|
| NIST FIPS 203 [1] | ML-KEM 算法及其参数集。 | 选择受支持的实现和适用的保证要求。 |
| IETF RFC 9846 和 RFC 10024 [2, 3] | TLS 1.3 及三个可互操作的 ECDHE/ML-KEM 命名组。 | 选择可接受的组、客户端兼容性及策略实施位置。 |
| IANA TLS Supported Groups [4] | 线上标识符和注册表推荐状态。 | 在证据中继续区分未知值和旧值。 |
| NIST IR 8547 和 CSWP 39 Update 1 [5, 6] | 迁移与密码敏捷性指南。 | 清点依赖、指定负责人并规划可回退的变更。 |

新建并通过验证的握手可以证明该段 TLS 连接协商了哪一个密钥建立组。证书链、签名算法和服务身份仍是独立控制项。对于受监管的部署，应根据适用的验证要求和安全策略核实具体模块、版本及运行模式。仅凭协商出的组名无法证明其状态。[1, 3, 7, 8]

**范围。** 实例涵盖到 HTTPS 终结点的新建 TCP/TLS 连接。若部署中使用 QUIC、TLS 拦截、客户端证书、会话恢复或应用授权，则各自需要独立证据。本地测量只能证明某一组构建组合上的行为，不提供生产吞吐量估算。

<!-- page -->

## 1. 为每条 TLS 链路选择策略

列出每个可从外部或内部访问的监听器。逐一记录 DNS 名称、端口、TLS 终止负责人、后端或副本 ID、客户端库、CA 包、证书负责人和回滚联系人。将浏览器到 CDN、CDN 到源站的链路分别画出。源站上的绿色检查并不能说明浏览器与 CDN 协商了什么。将健康探测、旧版 SDK、服务网格 sidecar 和批处理客户端纳入兼容性清单。根据数据敏感度及需要保密的时长确定优先级。[5, 6]

客户端兼容时希望使用目标组、同时仍允许指定经典客户端连接时，选择**优先混合**。记录每一个获批回退组。若必须拒绝使用其他组的客户端，且服务负责人接受兼容性代价，则选择**强制混合**。切换公共路由前，先使用分阶段监听器和金丝雀。以上均为部署决策。使用 TLS 的新应用协议另有 RFC 9852 的 TLS 版本指南。[2, 3, 9]

| TLS 1.3 组 | 十进制 / 十六进制 | IANA 推荐 |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

RFC 10024 列出了全部三个组。IANA 标记为 N 可能表示该组适用于专门用途。切勿将无法识别的值重新标记为经典组，并将历史 Kyber 草案组与标准化组分开处理。本文以 X25519MLKEM768 为具体目标。仅支持另外两个标准混合组之一的客户端不属于此严格示例的适用范围。[3, 4]

### 预检实际二进制文件

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

记录构建和运行时库版本。CLI 与服务器可能链接到不同库。检查 CLI 是否列出目标组，使用部署中的 NGINX 构建执行配置测试，并通过连接确认结果。Provider 限制或证书选择可能改变可用组合。保留现有证书链、主机名及客户端认证要求。[7, 10, 11, 12]

<!-- page -->

## 2. 配置并推出金丝雀

以下片段应加入已有且证书和私钥有效的 HTTPS 服务。使用专用测试监听器，或确保其默认服务器及共享地址的所有虚拟主机配置一致。某些 TLS 指令会在按服务器名选择之前生效。首先确认服务负责人启动 NGINX 的方式，包括二进制文件、配置路径、prefix 及命令行覆盖项。[10, 13, 14]

**优先策略。** 先确认监听器的实际配置已启用 TLS 1.3，再将混合组放在独立的首选元组中。保留监听器获批的协议下限和现有证书设置。此例允许三个经典回退组。

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

在 OpenSSL 3.5 中，斜杠分隔优先级层级，冒号分隔同一层级的成员。客户端通告混合组但最初只发送经典 key share 时，可收到针对优先混合组的 HelloRetryRequest；该次握手会多一次往返。下一页的对照测试会检验此差异。[2, 10, 11]

**严格策略。** 对要求执行新的 X25519MLKEM768 交换的专用受管监听器，可使用以下配置：

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

优雅重载后确认行为。旧 worker 上的既有连接可以完成。若要求新握手，应测试旧会话或新保存的会话是否确实能恢复。在我们的严格测试中，服务器仍发送了 TLS 1.3 ticket 消息，但尝试恢复时回退为新握手。OpenSSL 区分有状态和无状态 ticket。[10, 15, 16]

**部署。** 保留获批的先前配置及其修订版本。使用部署中的二进制文件、prefix 和配置路径运行 `nginx -t`。若成功，则通过服务常规机制重载，检查错误日志，并逐个金丝雀副本测试新连接。回滚时恢复先前修订、验证、重载并重复测量。任何放宽严格策略的操作都应与负责人协调。[13, 14, 15]

<!-- page -->

## 3. 证明客户端实际协商了什么

在 Bash 中，将示例值替换为证书上的主机名、你负责的端点 IP 和端口，以及可信 CA 文件。固定副本时保持主机名不变。SNI 用于选择虚拟主机；主机名验证用于检查证书身份。显式的遇错即退出选项可确保验证失败会终止测试。[7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

每一行都使用新进程，并分别保留每次调用的 stdout、stderr 和退出码。记录日期、目标、SNI、offer、证书验证、协议、组及任何 TLS alert。组与密码套件分别报告。在 OpenSSL 3.5.9 上，混合测试显示“Negotiated TLS1.3 group”，经典测试显示“Peer Temp Key”。超时、DNS 错误、一般性断开或证书失败，都不足以证明策略已执行。较早的 TLS alert 无法认证其发送方；应与同一路径上已验证的正向对照配对。[2, 7, 11, 17]

| 新客户端 offer | 允许 TLS 1.2 的优先金丝雀 | 严格金丝雀 |
|---|---|---|
| 仅 TLS 1.3 混合组 | 已验证的混合组 | 已验证的混合组 |
| TLS 1.3 两类均有，先发送 X25519 share | 已验证的混合组 | 已验证的混合组 |
| 仅 TLS 1.3 经典组 | 已验证的 X25519 | 握手失败，alert 40 |
| 仅 TLS 1.2 经典组 | 已验证的 X25519 | 协议版本错误，alert 70 |

这些是在测试构建上的实测结果。单纯冒号分隔的服务器列表在另一项对照中，第二行协商为 X25519。保持 SNI 不变，只将用于身份验证的主机名改为错误名称，此时身份验证失败。启用了 TLS 1.2、但没有双方可用 ECDHE 组的监听器也拒绝了 TLS 1.2 offer，alert 40。声明禁用了某版本前，应检查生效的协议设置。跨 IP 家族、客户端栈和副本重复测试。

<!-- page -->

## 4. 观测流量、漂移与恢复

**请求。** 在 `http` 作用域添加简短日志格式，并在 TLS 监听器引用它。若定义新的 `access_log` 会覆盖继承设置，应显式保留服务的普通访问日志。测试最终实际用于日志记录的位置。每条记录代表观测链路上已完成并记入日志的请求。Keep-alive 可让一次握手产生多条记录；被拒绝的握手可能一条也没有。[10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

使用所选的 `$ssl_curve` 字段。`$ssl_curves` 描述客户端的 offer。用已知客户端完成的请求检查日志。名称和十六进制 ID 都应识别；测试中的 NGINX 为混合组写入 `0x11ec`。使用 `$ssl_session_reused` 将复用会话的请求单独归类。这类请求记录的组可能来自较早的一次握手。分别记录字段缺失、未知 ID、语法错误、经典组和已识别混合组。独立于进程存活状态监控日志新鲜度和计数器变化。可选的 `buffer=4k flush=1s` 会合并写入并延迟可见性。根据实测请求量设置轮转和保留期限。[4, 10, 18]

**漂移。** 为每个监听器和副本记录预期策略。保持二进制文件、路径前缀、配置文件路径和启动参数一致。将成功执行的 `nginx -T` 输出与同一 prefix 下获批配置比较；精确摘要也会因注释和文件名变化。原始 dump 应保密。命令成功后才计算哈希。另用测试矩阵检查实时行为。磁盘指纹变化但握手匹配，可能表示编辑尚未重载。严格监听器上的已验证经典连接成功且磁盘匹配，则属于可采取行动的漂移。检查副本选择、重载错误及旧 worker。其他副本上的时间戳和成功测试无法补足缺失证据。[13, 15]

**运行。** 决定服务级目标关注请求还是握手。以已分类请求作为经典占比告警的分母，并单独跟踪证据覆盖率。为运行环境设定最小流量、持续时间和新鲜度要求。保留首次确认的策略违规。对暂时性传输错误采用有界延迟重试，保留尝试历史，并明确显示“无法判定”。告警恢复必须要求新鲜且可归因的证据。[19]

**晋级记录。** 保存获批修订、二进制、信任设置、逐目标矩阵、请求计数和覆盖率。在代表性负载下演练回滚、长连接、会话复用、客户端兼容性和延迟。测试会话时，在受保护的临时文件上使用 `s_client -sess_out` 和 `-sess_in`，并检查报告的 New/Reused 结果。加入可恢复的正向对照。将保存的会话材料视为敏感信息。[16, 17]

<!-- page -->

## 5. 手工保留可审计记录

**比较经审查的磁盘配置。** 在 Bash 中使用与服务相同的二进制文件、prefix、配置和权限。在已知良好的金丝雀上运行一次。审查其配置及握手结果后，将打印出的摘要与获批修订一并保存。后续检查时单独保留获批值并重新执行命令。只对 stdout 计算哈希；NGINX 诊断信息写入 stderr。Bash 的 `pipefail` 会传播配置 dump 失败。[13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

匹配的摘要覆盖相同路径上的配置文本。引用的证书内容、进程已加载的版本以及外部终止器身份需要另行检查。若已启用可选 NGINX 1.31.5+ Control API，获授权的本地运维人员可以通过 `GET /1/control/config` 比较 master 内存中的配置。注意其 socket 权限和敏感响应。较早的测试构建不具备此功能。[13, 20]

**统计有界请求样本。** 对上一页的三列格式，选取封闭区间，例如单一监听器经轮转、flush 后的日志段。此命令按协议、协商组和复用状态分组，不假定组允许列表完整。

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

明确记录字段缺失、无效记录和无法识别的名称。依据 IANA 规范化组 ID，再用经典请求数除以已识别经典与已识别混合请求数之和。记录已分类计数和总数以及占比。分母为零时，报告流量不足。合成的已验证 HTTP 请求可以独立检查日志路径是否仍在记录新观测。[4, 10, 18]

**每条测试路径各留一行。** 保存修订、二进制及 provider 版本、时间、副本/IP、SNI、offer、证书链/主机名结果、所选版本及组或失败原因。变更时添加前后结果、运维决策和回滚修订。此记录有助于后续工程师区分策略变化与客户端或路由变化。

<!-- page -->

## 参考资料与方法

资料核验日期为 2026 年 12 月 4 日。运维建议综合标准、厂商机制和所述 loopback 对照。RFC 要求、实现行为和本地策略选择的适用范围各不相同。这是一份基于一手资料和内部对抗性审查的技术指南。

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final)。ML-KEM 标准，2024 年 8 月。出版页面链接到适用勘误。
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html)。TLS 1.3，2026 年 7 月，标准轨道。第 4.1–4.4 节涵盖协商和认证。取代 RFC 8446。
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html)。混合密钥协商机制，2026 年 8 月，标准轨道。第 4–7 节涵盖组、上下文、安全性和分配。
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)。注册项 4587–4589 和历史草案条目。
5. [NIST IR 8547，最终版](https://csrc.nist.gov/pubs/ir/8547/final)。后量子密码标准迁移，2026 年 10 月。
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final)。实现密码敏捷性的考量，2026 年 6 月。
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html)。TLS 中的服务身份，2023 年 11 月，标准轨道。第 4–6 节。
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules)。已验证模块及已发布安全策略。
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html)。使用 TLS 的新协议必须要求 TLS 1.3，2026 年 7 月，BCP 195。
10. [NGINX HTTP SSL 模块](https://nginx.org/en/docs/http/ngx_http_ssl_module.html)。组选择、协商和 offer 变量、协议、ticket 与会话指令。
11. [OpenSSL 3.5 组配置](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/)。组元组、优先级和初始 key share。
12. [OpenSSL 3.5 list](https://docs.openssl.org/3.5/man1/openssl-list/)。受支持组列表。
13. [NGINX 命令行参数](https://nginx.org/en/docs/switches.html)。配置、prefix、测试和 dump 标志。
14. [NGINX 虚拟服务器选择](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)。地址、默认服务器和 SNI 选择阶段。
15. [控制 NGINX](https://nginx.org/en/docs/control.html)。重载验证、worker 交接和失败变更。
16. [OpenSSL 3.5 SSL 选项](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/)。TLS 1.3 会话 ticket 和 SSL_OP_NO_TICKET。
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/)。对端验证、SNI、组、会话输入/输出及结果检查。
18. [NGINX HTTP 日志模块](https://nginx.org/en/docs/http/ngx_http_log_module.html)。请求日志、位置选择、缓冲和 flush 行为。
19. [Prometheus 查询函数](https://prometheus.io/docs/prometheus/latest/querying/functions/)。计数器增量、缺失样本和范围窗口。本文告警阈值由运维人员决定。
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests)。可选的内存配置和重载接口，1.31.5 引入。
