# 按事件运行检查

在可运行 probe 和 drift 检查的 Python 环境中安装 wheel。复制 `runner.example.json`，将示例 origin 替换为你负责的地址，并提供已审查 baseline 和 NGINX 路径。target 参数中的路径相对于 registry 所在目录解析。runner 使用自己的解释器执行检查。`fixture` target 会在加载插件的情况下运行可信 pytest 套件。参数应指向你自己的测试，并安装其依赖；若需单独 helper 解释器，可设置 `PQTLS_PYTHON`。fixture target 的工作树和测试必须与 CI 作业处于同一信任边界内。

## 选择投递模式

| 模式 | 输入与执行 | 输出 |
|---|---|---|
| 事件触发 | 从成功的部署或 reload hook 调用 `pqtls-run trigger`。每种事件类型路由至配置的 targets。 | 每个 target 一个 JSON 结果。退出码可用于流水线门禁。 |
| 流 | 将每行一个 JSON 对象管道输入 `pqtls-run stream`。每个完整事件立即启动。 | 每处理一个事件后为每个 target flush 一个结果；stdin 保持打开。 |
| 批处理 | 将相同格式输入 `pqtls-run batch --batch-size 25`。填满批次或输入关闭时启动。targets 顺序运行。 | 每批一个 JSON 对象，按输入事件分组结果。EOF 会 flush 最后不完整批次。 |
| 队列投递 | 任意输入模式加 `--queue /path/to/checks.sqlite`。批次准入共享一个事务。 | producer 在提交后确认；独立本地 worker 执行检查并保存结果。 |

部署流水线应为每个事件提供稳定 ID。reload hook 只应在 reload 成功后提交。

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

输入行示例：`{"id":"reload-42","type":"nginx.reloaded"}`。若 registry 位于原始 `execution` 目录，fixture 示例中的 `ci.test` 事件会选择打包的上传套件。事件只提供 ID 和注册类型；运维人员通过 registry 控制端点、参数和路由。CI 步骤、服务 hook 或消息消费者可调用 CLI。面向 Web 的事件接收器需要单独 adapter。

## 重试设置

默认情况下，Python 检查只运行一次。`retries` 表示**额外尝试**次数；例如 2 表示最多总计 3 次。在 `retry` 下设置 runner 全局策略，在 `check_types` 下覆盖检查类型，也可在每个 target 上设置可选 `retry`。字典按此顺序合并，具名操作再覆盖其有效设置；按原因预算可进一步减少次数。target 的 `deadline` 限制包含重试和退避的整个受管检查（默认 120 秒）。

| 字段 | 含义 | 默认值 |
|---|---|---|
| `retries` | 单个作业中每项操作最多的额外尝试 | 0 |
| `delay`, `factor`, `cap` | 首次等待秒数、倍数（固定延迟用 1）、等待上限秒数 | 0.25, 2, 10 |
| `jitter` | 0–1 的比例。每次等待在 `delay × (1 − jitter)` 与当前封顶延迟之间均匀采样。 | 0 |
| `operations` | 单项操作覆盖。可用名为 `probe`、`resolve`、`config`、`hybrid_capable`、`classical_only`、`tls12`、`metrics`、`helper_start`。 | 继承 |
| `reason_limits` | 某种原因允许的额外尝试次数。0 表示禁用该原因重试。支持 `timeout`、`dns`、`name_resolution`、`connection_error`、`nginx_timeout`、`io_transient`、`helper_timeout`、`helper_busy`。 | 操作预算 |

例如，示例为 API probe 的 timeout 最多重试一次；所有作业中 probe 的 `dns` 原因最多重试一次；NGINX 配置 dump 不重试。drift resolver 使用单独的 `name_resolution` 原因。遇到混合暂时性错误时，各原因上限和操作总上限都生效。

独立工具可将内部重试策略放在单独 JSON 文件，并使用以下公开选项。环境变量 `PQTLS_RETRY_JSON` 的默认项与文件合并。独立 `--retries` 覆盖通用和操作重试次数，但仍受各原因上限约束。受管作业使用解析后的 registry 策略。

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

经典协商、证书验证失败、明确 TLS 拒绝和已确认漂移都是相应操作的终态观测。helper 重试只覆盖启动。普通检查重试不会再次运行 pytest 断言或应用请求。崩溃恢复可能重放整个排队套件；有不可重复副作用的测试应选择 `--crash-retries 0`。暂时性 snapshot 写入错误可重复发布，但不会重复握手。独立命令将重试警告和耗尽错误作为 JSON 写入 stderr；受管 runner 会把诊断纳入结果。

## 队列操作与故障处理

在持久本地存储的可写目录中创建数据库，并在同一主机运行 worker。producer 会保存每项检查的参数和解析后的重试策略。保持 CA、baseline 和配置文件可供 worker 使用。

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- 一个数据库支持并发 producer 和一个 worker。同一事件的所有 target 一起入队。超过容量的事件返回 `queue_full` 和退出码 2。producer 使用相同容量；有空间时重新提交被拒事件。默认容量为 10,000 个未完成作业。
- 保留期间再次提交相同 ID/type 会返回 `duplicate`；type 冲突返回 `id_conflict`。inline 模式对每个输入都执行，包括重复 ID。
- worker 在输出前保存完成结果。若在提交结果前中断，可能重放作业；默认允许额外启动一次。`--crash-retries 0` 会在恢复时记录明确的中断作业错误。检查期间被杀死的进程可能留有子进程完成该次尝试。应将指标发布等外部效果视为可重复。本队列面向本地、至少一次且崩溃恢复有界的处理。
- `work` 会排空待处理作业后退出；`--limit N` 限定次数，`--follow` 则等待新事件。`result` 返回 pending、running 或 completed 状态、启动次数及已保存证据。其退出码描述查询；检查结果请读取存储的作业退出码。prune 删除已完成记录及其去重历史。
- 无效事件会报告对应行，之后继续处理。runner 配置无效、存储错误、单作业 deadline 或检查进程失败均会产生错误。runner 对无法判定检查或运维故障返回 2，enforcement 模式策略违规返回 1，成功执行返回 0。仅报告模式的 probe 可对经典组警告并返回 0。fixture target 报告 pytest verdict、退出码和最终摘要行；测试失败为 1，pytest 配置或收集错误映射为 2。批次或 drain 返回最大退出码。队列 producer 返回 0 仅表示已准入。
- 每个已完成 probe/drift 作业在可用时携带 TLS 证据，即使指标快照发布失败。硬 deadline 可能在检查产生完整证据前中断它。限制数据库和日志的访问者为处理这些证据的运维人员。

## Collector 与集成

独立 Rust 进程持续跟随 NGINX 日志。`--poll-ms`、`--retry-ms`、`--retry-max-ms`、`--max-retries` 控制每个 collector 的轮询和源恢复。默认每 100 ms 轮询，固定 100 ms 无限重试。成功读取会重置连续失败预算。封顶指数退避可设置更大的最大延迟。重试耗尽后 follower 停止，但 metrics endpoint 保持可用并报告 `pqtls_live_log_source_up 0`。修复源后重启。部分和畸形日志记录仍由现有有界 parser 和计数器处理。

GitLab Pushgateway 示例为 curl 投递提供 `PQTLS_PUSH_RETRIES`、`PQTLS_PUSH_RETRY_DELAY`、`PQTLS_PUSH_TIMEOUT`。Slack 通知分组和投递仍由 Alertmanager 负责。作业重试设置只应用于检查；通知时序见 [Slack 集成](../monitoring/slack/README.md)。
