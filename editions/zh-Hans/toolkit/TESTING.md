# TLS 工具包验证指南 · 0.8.0

## 如何理解三类测量

| 工具 | 观测来源 | 正向结果表示 | 无法据此证明的示例 |
|---|---|---|---|
| `pq_tls_server` | 临时 loopback 服务器上完成的 GET 或定长 POST 请求的服务端组。 | 至少一个请求完成；其所有观测组均为 X25519MLKEM768；fixture 未记录握手错误。 | 生产 CDN 是否使用该组。 |
| `pqtls-check` | 探测器发起的一次证书和主机名均已验证的 TLS 1.3 握手。 | 该端点在此网络路径上从探测器 offer 中选中了 X25519MLKEM768。 | 应用客户端是否发出相同 offer，或其 HTTP 请求是否成功。 |
| `pqtls-collector` | NGINX TLS 终结点专用 access log 记录。 | 每次 `hybrid` 递增代表一个记录组匹配 collector 混合允许列表的 HTTPS 请求。 | 唯一客户端或握手数，以及未观测 CDN 链路上的流量。 |

**示例：** fixture 和 probe 都可能报告混合组，而 collector 统计到经典请求。两个测试都使用了支持混合组的客户端；到达同一终结点的其他客户端仍可协商 X25519。认为测量相互冲突前，应检查观测网络链路和客户端群体。

fixture 和 probe 目标是 X25519MLKEM768。collector 还识别 SecP256r1MLKEM768、SecP384r1MLKEM1024，以及这三种混合组各自的十六进制 ID。证据缺失会继续显式呈现：Python 工具标为 `inconclusive`；collector 则根据日志内容分别报告 `missing`、`unknown` 或无效记录指标。

## 可重现的场景

| 组件和场景 | 预期证据 | 执行方式 |
|---|---|---|
| Fixture：带 query 的 GET、空 POST、140,000 字节 POST | 每种情形均产生两个新连接和两个混合观测；大正文跨多次读取。 | 应用 HTTP 客户端 → 真实 loopback TLS helper。 |
| Fixture：HTTP 拒绝 | PUT 和分块上传返回 501；负 Content-Length 返回 400。都不产生已完成请求证据。随后有效上传增加一条观测。 | 标准库 HTTPS 客户端和 helper。 |
| Fixture：TLS 失败或空闲 | 仅支持 TLS 1.2 的客户端产生握手错误。成功握手但不发 HTTP 请求时不增加组观测。空闲 fixture 的 pytest session 导出一个无法判定结果。 | 真实 TLS，另运行独立 pytest 并检查 metrics 文件。 |
| Fixture：混合组和并行客户端 | HTTP 成功可以与经典组及失败的混合组断言同时出现。并行 worker 观测只聚合一次。 | 现有 urllib/HTTPX 和 pytest-xdist 回归测试。 |
| Probe：经典服务器 | 默认模式输出经典 JSON 并退出 0；enforcement 输出相同观测并退出 1。已验证成功探测不发送 HTTP 字节，即使 URL 带路径。 | 对本地 TLS 服务器运行 CLI 子进程。 |
| Probe：错误主机名、不可信链、仅 TLS 1.2 服务器 | 名称错误和不可信链报告 `certificate_verification`；TLS 版本不匹配报告 `tls_handshake`。enforcement 退出 2。 | 本地证书、真实 TLS 握手和 metrics 文件检查。 |
| Probe：拒绝连接、TLS 停滞、缺少 CA 文件 | 分别报告 `connection_error`、`timeout`、`local_tls_configuration`。快照含一项无法判定测量、正向测量为零。 | 保留的 loopback 端口、静默本地 listener 或不存在的本地 CA 文件。 |
| Probe：参数无效 | 无效 URL、URL 内凭据、无效端口、非正或非有限 timeout、无效指标标签均在连接前失败。已有快照会保留。 | 带连接 sentinel 的 CLI parser。 |
| Probe：DNS、IPv6 URL 解析、旧解释器 | resolver 失败映射为 `dns`。带方括号的 IPv6 URL 传递预期主机和端口。无法检查组时产生 `unsupported_runtime`。 | resolver/连接 stub 用于确定性测试；Python 3.12 也实际执行运行时能力检查。本轮未测 IPv6 网络。 |
| Collector：源生命周期 | 默认跟随新条目；`--from-start` 重放文件；重启时重置计数；可读取启动后创建的日志；轮转时排空旧日志迟到写入。 | 发布版可执行文件、真实临时文件和 HTTP scrape。 |
| Collector：解析和标签 | 将代表性字节流在每个可能边界切分，汇总仍相同。512 字节记录接受；513 字节使 invalid 计数增加一次，下一有效行仍被计数。未知值保持在一个 series。 | Rust 单元测试，包括畸形记录和无效 UTF-8。 |
| Collector：实时 NGINX | 每种 NGINX 日志预设（无缓冲、缓冲）均统计 1 个混合和 99 个经典请求。98 个经典请求共用同一 TLS socket。缓冲计数在 NGINX 仍运行时 flush 后检查。此配置下普通 HTTP 请求和仅握手连接增加零条记录。 | NGINX、OpenSSL、标准库 HTTPS 客户端及对打包程序的 HTTP scrape。 |
| 告警规则 | 经典流量占比恰为 5% 时不触发；只有缺失证据的流量可触发证据告警；无效记录告警会触发并恢复。另测试静默流量、scrape 失败、过期快照和回归。 | 两套 Prometheus 规则测试，使用 `promtool` 合成时间序列。 |

## 验证端点强制策略

两个可选 NGINX 配置有独立的 loopback 集成套件。对 RSA 和 ECDSA P-256 证书，混合组专用客户端及先发经典 key share 但通告混合组的客户端均协商 X25519MLKEM768。优先配置的测试 listener 也服务了仅 TLS 1.3 经典客户端和 TLS 1.2 客户端。必需配置在 HTTP 请求到达 handler 前拒绝两者。兼容性及推出细节见[策略指南](nginx/README.md)。

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## 验证磁盘与运行时漂移

在安装 wheel 且 Python 能识别组的环境中运行 `python nginx/test_drift.py --nginx /usr/sbin/nginx`。测试从必需端点开始，将包含策略改为优先混合，reload；恢复严格文件后再次 reload，并检查磁盘和运行时结果的各组合。还检查优先基线、不可读/无效证据、不可信证书情形及逐维度导出指标。[解读结果](nginx/DRIFT.md)

## 本地验证 Slack 投递

[Slack 集成 smoke test](monitoring/slack/README.md#verify-locally) 使用 Alertmanager 原生 Slack receiver 和 loopback webhook 替身。测试预期 4 条 firing 和 4 条 resolved Slack 通知，并另投递给原有 receiver。无关控制告警只到达原有 receiver。

## 运行套件

解压发行包并进入 `pytest-pqtls` 目录。以下命令假定 POSIX shell 和与 OpenSSL 3.5+ 链接、支持混合组的 Python 3.15+。安装测试依赖可能需要网络。TLS 验证测试使用 loopback。

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

测试较旧的应用解释器时，在独立 Python 3.12 环境用其 test extras 安装同一 wheel。使用 `--pqtls-python=/absolute/path/to/the/3.15/python` 运行 pytest。客户端仍使用 Python 3.12 及其 TLS stack；正向混合测试要求该 TLS 库支持混合组。

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

smoke harness 需要支持 loopback 的主机、OpenSSL CLI，以及支持混合组的 NGINX HTTP SSL 构建。省略 `--nginx` 可运行文件跟随场景。其他 Unix 架构可用 `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` 从源码构建，并将 `collector/target/release/pqtls-collector` 用作可执行文件。

## 验证范围

Python 套件还覆盖重试预算、证据保留、流式和批处理输出、事务性队列准入、事件身份、重启恢复和作业 deadline。collector 可执行程序套件测试其可配置源重试限制。参见[执行指南](execution/README.md)。

发行版测试使用 x86-64 Linux、Python 3.15.2 和 Python 3.12.16（配独立 3.15.2 helper）、OpenSSL 3.5.9、NGINX 1.26.3、Rust 1.85.1、promtool 2.53.3。套件验证这些配置上的行为。生产吞吐量、日志开销、HTTP/2 或 HTTP/3 流量及其他 TLS 终结点须单独测量。
