# pytest-pqtls 0.7.0 对抗性审查

**2026 年 12 月 4 日 · 产品审查与发布决策**

该工具包能够在受控测试中区分 NGINX 的优先和强制配置，并在真实请求上观测混合密钥交换。适合在监督下开展 staging 试点。**暂缓将其 runner 退出码或 fixture 指标作为唯一生产发布门禁。** 测量部分失败后，两者仍可能给出成功信号。下文五项发现按其所述条件具有高影响。优先级较高的修复涉及证据处理和进程监督。不建议更改密码学原语。

本交付包就是已审查的确切发布版本。其 SHA-256 为 `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`。除非标示了其他目录，`jobs.py:85` 等引用均指该归档中的 `src/pytest_pqtls/`。列出的修复均为建议变更。

## 审查方法

四名新启动的 GPT-6.2 Sol agent 均使用 extra-high 推理，各自承担独立任务。一名技术审查员检查 TLS、fixtures、collector 和证据；另一名检查重试、队列和 runner 生命周期、Prometheus、CI 及打包。两名研究审查员分别将产品与官方标准及实施指南进行独立比较：一名聚焦 IETF、IANA、NIST，另一名聚焦 NGINX、OpenSSL 和运维流程。负责人检查发布路径、源文档、归档摘要和选定观测，重跑交付测试套件并重复手工握手矩阵。这是一次内部软件审查，观测结果可在本地复现。

**优先级约定。** 高表示存在虚假成功、不安全文件替换或未受控进程，并会造成显著运维后果。中表示证据丢失、诊断误导，或在较窄条件下发生运维故障。低表示范围有限的校验或状态报告缺陷。优先级表示部署影响，不是正式漏洞评分。

## 高优先级发现

### H1. 被中断的探测仍可通过部署门禁

**观察。** 已完成经过验证的握手。探测发出结果后，在写入指标快照前收到 SIGTERM。Linux 上子进程状态为 −15，快照缺失，而 `pqtls-run trigger` 返回 0。负责人独立观察到相同结果。JSON 中的协商组是真实的，但整个作业成功状态不正确。队列处理也使用相同的退出状态汇总逻辑。实际复现这一现象的是直接触发的作业。参见 `jobs.py:111–125`、`runner.py:56, 79–83`。

**运维操作。** 对必需检查，在晋级前验证作业和子进程结果、预期的新鲜制品及其身份。信号中断或缺少必需发布物时应拒绝晋级。**修复标准。** 将意外退出/信号规范化为结构化运维错误并返回 2，同时保留原始子进程状态及 TLS 证据；为 inline 和队列作业都加入断言。

### H2. fixture 可能在失败握手仍被记录时断言成功

**观察。** fixture 先收到一个已验证的混合请求，随后拒绝 TLS 1.2 尝试。立即执行断言时，helper 可能尚未写入错误，因而读到较早快照。技术审查员在 30 次迭代中看到 19 次误通过，负责人另 30 次中看到 22 次。这些结果证明存在调度竞态，但不应外推为生产发生率。两项现有测试会在断言前再发一个成功请求，从而与顺序执行的 helper 同步。参见 `_server.py:36–46`、`plugin.py:86–110`、`tests/test_fixture.py:52, 131`。

**运维操作。** 对有意触发拒绝的测试，直接断言被拒客户端的结果并保留该证据。**修复标准。** 为 helper 中所有已启动操作提供显式屏障，再返回一致快照。测试拒绝后立即断言的情形，不插入其他请求或任意 sleep。

### H3. xdist worker 丢失可能产生新鲜且全为混合组的 fixture 快照

**观察。** 一个 worker 报告了正常 fixture 观测。随后，含 fixture 的测试丢失 worker。Pytest 报告失败，但保存的指标显示 hybrid 1、classical 0、inconclusive 0。交付的 Prometheus 规则将此组合视为已验证混合。controller 收集 teardown 报告，并在收到任意计数时接受退出码 1。参见 `plugin.py:59–72`、`monitoring/pqtls.rules.yml:9–16`。

**运维操作。** 即便 TLS 快照新鲜，也应将 worker 丢失视为证据不完整。要求同时检查原始 pytest 结果。**修复标准。** 明确跟踪 fixture 观测不完整和 worker 丢失。崩溃必须导致证据无法判定；完整 TLS 观测下的无关普通测试失败应仍可区分。

### H4. 指标目标路径可覆盖被 include 的 NGINX 策略文件

**观察。** 有写权限时，若漂移检查将指标目标指向临时的活动策略 include，命令会返回 0 并用 Prometheus 文本替换该文件。随后 NGINX 配置测试失败。检查器保护了主配置和基线路径，但最终原子替换仍可能指向被 include 的文件。参见 `drift.py:199–205, 224–229`、`metrics.py:63`。

**运维操作。** 只授予检查器对配置、基线和信任输入的只读权限；写权限仅授予单独的指标目录。**修复标准。** 测量前限制或验证目标路径，包括配置 include 和显式输入。添加测试，确认拒绝目标后原始字节未变，且有效指标目录仍可用。

### H5. fixture 截止时间可能未清理 TLS helper

**观察。** 一个真实 fixture 超过受管的两秒 deadline。runner 报告 `job_deadline`，但 helper 仍接受本地连接。deadline 处理会终止直接的 pytest 进程，而 helper 通常在 pytest 中清理。重复发生可能留下监听器、进程和临时材料。参见 `jobs.py:84–88`、`plugin.py:136, 157–164`、`_server.py:98`。

**运维操作。** 每个受管 fixture 作业都应运行在有界生命周期的进程作用域或容器中，并在终止时清理整个作用域。**修复标准。** 在支持的平台上监督子进程，超时后回收，并验证 helper 进程、开放端口和临时凭据均已清除。

## 其他发现

| 优先级与位置 | 证据和后果 | 修复及回归标准 |
|---|---|---|
| 中；无人值守监控时可能为高 · `collector/src/follow.rs:22–30, 110–122` | 轮转期间，替换用 FIFO 在常规文件检查前阻塞日志 open。常规文件恢复后，两条新记录仍未计数，source health 仍为 1。 | 使用非阻塞 open、验证打开文件类型并跟踪上次成功 poll 年龄。跨多轮测试 healthy file → FIFO → healthy file。修复前独立监控日志新鲜度。 |
| 中 · `jobs.py:85–86`, `runner.py:79–80` | 完成的测试输出一个非 UTF-8 字节。worker 严格解码失败，未保存结果；作业保持 running，恢复时可能重放副作用。 | 采用明确解码策略捕获字节，并在适当情况下保存每作业终态错误。二进制输出测试及其队列后继项应只完成一次。 |
| 中 · `runner.py:34–37`, `jobqueue.py:70–74` | 路由删除后重放保留事件，返回未配置类型错误，而非重复事件确认。 | 在事务中验证 envelope 并查找保留的 ID/type，然后再为新事件解析路由。测试路由变更和类型冲突。 |
| 中 · `jobs.py:91–109`, `plugin.py:175–176` | helper 启动曾暂时失败后恢复。默认 pytest 捕获下，受管结果没有重试诊断；关闭捕获的同一测试则能看到。 | 使结构化诊断不受 pytest 输出捕获影响。开启/关闭捕获时测试应有相同重试警告和判定。 |
| 中 · `monitoring/pqtls.rules.yml:9–30` | 上次混合运行 24 小时 10 分后规则才报告高严重度回归。重复评估让记录的混合状态显得更新，承诺的 24 小时边界取代了预期 warning。 | 在历史查询中传递实际已验证运行完成时间。持续 scrape 时测试 24 小时内外边界。 |
| 中 · `drift.py:74, 94–101` | resolver 仅用首个地址。IPv4-only 监听器正常时，若首个 DNS 结果为 IPv6，漂移为无法判定，而固定 IPv4 检查却匹配。 | 评估不同的获批地址，或选择可达地址并在所有 offer 中保持一致。记录未测路径；保留证书和策略失败可见性。 |
| 低 · `probe.py:26, 63` | 极大的有限 socket timeout 通过校验，随后触发未捕获溢出；没有 JSON，返回常用于经典 TLS 的 enforcement 结果 1。 | 连接前校验平台支持的范围。过大值必须作为无效输入返回 2。 |
| 低 · `ci/gitlab-pqtls.yml:16–24` | 无效输入且无快照时，probe 返回 2，CI 模板返回 1。流水线失败，但原因代码变得含糊。 | 保留 probe 错误，或明确将缺少发布物分类为运维失败。测试制品缺失的作业。 |

## 与官方指南的一致性

| 产品主张或假设 | 审查结果 | 使用影响 |
|---|---|---|
| 目标是标准化混合组。 | 一致。RFC 10024 定义三个 ECDHE/ML-KEM TLS 1.3 组。collector 识别的组 ID 与 IANA 一致。 | probe、fixture、严格配置以 X25519MLKEM768 为中心；collector 也统计另外两个。仪表盘应保留此区别。[RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| 优先策略会升级最初发送经典 share 的客户端。 | 对受测构建和 offer 一致。斜杠分隔的首选元组协商为混合组；同一对照中，混合组在前的扁平冒号列表选出 X25519。 | 加密库或监听器变更后，测试“通告组/初始 share”组合。[OpenSSL 组优先级](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| 拒绝 TLS 1.2 offer 即证明禁用了该版本。 | 作为普遍主张证据不足。更改后的监听器虽然启用了 TLS 1.2，但因 ECDHE 参数不兼容而拒绝。确切发布版结果为磁盘漂移、运行时匹配。 | 将运行时匹配理解为对抽样 offer 的结果。用有效监听器设置佐证版本禁用。[NGINX HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| 严格设置可阻止会话复用。 | 严格本地测试中，新会话和先前保存的会话都产生了新握手。仍出现 TLS 1.3 ticket 消息。优先配置的对照恢复了会话。 | 变更前后检查 New/Reused，并对 ticket 签发措辞加以限定。[OpenSSL ticket 行为](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| 访问日志能揭示生产环境混合组使用情况。 | 它测量观测链路上记入日志的 HTTP 请求。多个请求可共用一个 TLS 连接；被拒握手可能贡献零条记录。`collector/src/metrics.rs:26–37` 还信任协议/组配对，会把标为混合 ID 的不一致 TLS 1.3 前记录计入。 | 定义分母；监控 unknown、invalid、新鲜度和独立成功信号。添加不可能配对的一致性检查。[NGINX 日志](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| 组检查成功证明更广泛的 PQ 迁移或合规。 | 检查只提供密钥建立的特定观测。认证、PQ 签名、模块验证、数据清单、其他终止点和组织政策仍需额外证据。 | 将结果对应到服务负责人、链路、构建和数据范围。手工流程可独立参考论文。[NIST 迁移指南](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## 基线验证与发布边界

- **85 个 Python 测试通过两次**：一次使用 Python 3.15.2，一次使用 Python 3.12.16 和独立的 3.15.2 helper。7 个 Rust 单元测试通过。可执行 smoke test 中两种 NGINX 日志配置均统计了 100 个请求。原生 NGINX 漂移测试、两套 Prometheus 规则以及向本地 Slack 兼容 receiver 发送 Alertmanager 触发/恢复通知均通过。
- 使用干净数据库的压力测试中，10 轮每轮 8 个并发提交仅接受 1 个，并确认 7 个重复项。已公布的每数据库单 worker 限制和有界崩溃重放是重要部署约束。
- 打包的 NGINX 策略测试及独立 OpenSSL 矩阵均在 loopback 通过。生产吞吐量和尾延迟、目标服务发现变更、异构客户端与副本、QUIC 等传输仍缺少证据。本地 Slack receiver 只证明该环境的消息格式和路由。
- **发布为开源需要负责人决策。** 51 项 ZIP 包含源码、wheel、Linux x86-64 collector 和文档。包顶层没有 LICENSE，Python 和 Rust manifest 也未声明许可证。对外称为开源之前，应选择再分发条款并加入相应文本和元数据。[开源定义](https://opensource.org/osd)
- **晋级发布。** 先修复 H1–H5，并与交付测试套件一起重跑验收测试。随后使用真实应用客户端、只读配置输入、逐副本身份和经过测量的回滚方案进行 staging。在无人值守告警前记录 collector 新鲜度限制。生产性能和 enforcement 组合的托管 CI 运行仍需单独验证。
