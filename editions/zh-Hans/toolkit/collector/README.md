# pqtls-collector 0.8.0

独立 Rust 可执行程序，用于观测 NGINX 为 HTTPS 请求记录的密钥交换组。它跟踪专用本地文件并通过 HTTP 提供 Prometheus 指标。Python fixture 和部署探测器可单独安装。

## 在 Linux 主机运行

在解压后的工具包根目录中，x86-64 Linux（glibc 2.34+ 和 libgcc_s）使用 `bin/linux-x86_64/pqtls-collector`。若解压工具去掉可执行位，请运行 `chmod +x bin/linux-x86_64/pqtls-collector`。其他 Unix 目标可用 Rust 1.70+ 本地构建 crate。

1. 将 `collector/examples/nginx-http.conf` 和相邻的 `log-modes/` 目录复制到 `/etc/nginx/pqtls/`（或自选配置目录）。在 NGINX `http` 块中添加：

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   对每个要测量的 HTTPS server，在其普通 access log 旁添加**一个**模式 include。默认设置为：

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   若要启用缓冲，请把该行中的 `unbuffered.conf` 换为 `buffered.conf`。向同一 TLS 日志路径写入的所有 server 必须使用相同模式。现有安装也可在专用 TLS `access_log` 指令中添加 `buffer=4k flush=1s` 启用缓冲。该日志只保留一条指令。

   | 模式 | Collector 何时可读取每条记录 |
   |---|---|
   | 无缓冲（默认） | NGINX 写入请求记录后，collector 下次读取文件时。 |
   | 缓冲（可选） | NGINX flush 其 4 KiB 缓冲区后。低流量时，下次 collector poll 前约延迟一秒；较高流量时缓冲区可更早填满。worker 突然退出会丢失待写记录。 |

   切换回无缓冲时，选择 `unbuffered.conf`（或移除两个缓冲参数），再按第 2 步验证并 reload。两种模式使用相同路径、collector 命令和 Prometheus 计数器。

   若 server 继承父级 access log，请在 server 重复继承指令，或在父级增加 collector log。检查 location 级 access-log 覆盖项。NGINX writer 和 collector reader 必须指向同一文件。容器应挂载日志目录，以便 reader 在轮转后看到替换文件。

2. 执行 `nginx -t`，再按常规部署流程 reload NGINX。NGINX 1.21.5+ 和 OpenSSL 3.0+ 支持已协商组变量。实际混合协商还要求客户端和终结点均支持该组。随附 live test 使用 NGINX 1.26.3 和 OpenSSL 3.5.9。
3. 以有该日志读取权限的用户启动 collector：

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. 发送 HTTPS 请求，再在另一个终端检查结果：

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

`pqtls_live_log_source_up 1` 表示最近一次 poll 文件可访问。有效样例：`pqtls_live_requests_total{class="hybrid"} 1`。用 collector 目录的 `examples/prometheus.yml` 配置 Prometheus。默认 listener 接受本地 scrape。远程 scrape 时，在可信监控网络上使用 `--listen PRIVATE_IP:9469`。端点提供无认证的明文 HTTP。

## 计数内容

每条完成的 access-log 记录使一个 request 计数器增加。连接复用和 HTTP/2 多路复用会让一个握手产生多条记录。失败握手以及没有生成 access-log 条目的 TLS 流量不在此指标范围内。专用日志应限定到服务目标客户端的 TLS 终结点。若 CDN 终止公共 TLS，源站 collector 观测的是源站链路。

| 指标或类别 | 含义 |
|---|---|
| `hybrid` | 允许列表中的 X25519MLKEM768、SecP256r1MLKEM768、SecP384r1MLKEM1024，按名称或 TLS 十六进制 ID 识别。 |
| `classical` | 允许列表中的 X25519、X448、NIST P-256/P-384/P-521 或 FFDHE 组，包括常见别名及 TLS 十六进制 ID。 |
| `missing` | 日志包含空组或 NGINX 缺失值标记。 |
| `unknown` | 组字段值不在上述列表内。其他混合组、实验组和独立 PQ 组在添加映射前均属此类。 |
| `pqtls_live_invalid_records_total` | schema 异常、编码无效或长度超过 512 字节的完整行。 |
| `pqtls_live_log_source_up` | 最近一次 poll 的文件跟踪健康度。源缺失或不可读时为 0。 |

专用格式为 `pqtls1|$ssl_protocol|$ssl_curve`。它不含客户端地址、URL、请求正文或用户提供的标签。NGINX 可按名称或十六进制记录协商组。复数变量 `$ssl_curves` 表示客户端提供的组。[NGINX SSL 变量](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## 告警和运行限制

[可选 Slack 集成](../monitoring/slack/README.md)可通过 Alertmanager 路由实时流量和 collector 健康告警。

示例策略在 5 分钟内经典流量超过已分类请求的 5%，且滚动 10 分钟内至少有 100 个已分类请求时发出告警。另有一条规则跟踪组证据缺口。阈值应视为部署设置。完全空闲但日志可读的端点不会触发组占比告警。空闲期间需要独立信号时，请使用工具包的主动部署探测器。

collector 每 100 ms 轮询一次空闲文件，并公开固定的一组序列。增加 NGINX 日志会为每个记录的请求增加一条格式化记录及相关 I/O。吞吐量及其对代理的影响需要针对具体工作负载进行基准测试。

对于 rename-and-create 轮转，应配置 NGINX 重新打开新文件。collector 会排空旧文件，并监视一个先前 inode，以接收延迟写入，直到空闲五秒或发生下一次轮转。推荐使用这种轮转方式。copytruncate 可能在两次轮询之间完成 truncate-and-regrow，导致跳过字节。默认启动位置是现有日志末尾。计数器保存在内存中，进程重启后会重置。停机期间写入的条目可能会遗漏。需要刻意重放时使用 `--from-start`，从当前文件的 byte 0 开始读取。重放指标应与实时抓取分开。

## 构建并重现检查

从 `collector` 目录运行 Rust build 和 unit test，无需第三方 crate。

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

NGINX test 使用同一 collector binary 测试随附的两种日志模式。每种模式发送一个 hybrid HTTPS 请求和 99 个 classical HTTPS 请求，其中 98 个复用同一 keep-alive 连接。测试还会发送普通 HTTP，并建立一个不发送 HTTP 的 TLS 连接。测试会在 NGINX 仍运行时等待完整计数，因此 buffered 预设会验证定时 flush。此测试要求 NGINX 和 OpenSSL CLI 均支持 X25519MLKEM768。

如果端点可达但所有请求计数均为 0，请检查文件健康 gauge，在 collector 启动后发送 HTTPS 请求，并确认相关 NGINX server 或 location 会生成专用日志。在测试配置中，仅进行握手的探测不会生成请求样本。有关启动、重放和告警案例，请参阅[验证指南](../TESTING.md)。

### 配置日志源重试

单次尝试使用 `--max-retries 0`；有界恢复窗口使用 `--max-retries 5 --retry-ms 100 --retry-max-ms 2000`。省略重试次数会持续恢复尝试。成功轮询会重置连续失败计数。使用 `--poll-ms` 更改空闲轮询间隔。达到重试上限后，metrics listener 仍可用，但源健康状态为 0。修复日志源后重启 collector。[重试与投递选项](../execution/README.md)
