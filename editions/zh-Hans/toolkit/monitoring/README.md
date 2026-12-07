# 监控 TLS 迁移

本工具包可在部署后执行一次性检查，也可导出已有 pytest 运行收集的证据。两种来源使用不同的 `check` 标签。每种来源都会为稳定的服务和环境发布一个快照。应用进程无需监控 agent 或 SDK。

## 检查已部署的 HTTPS 服务

在已安装 wheel 且 Python 3.15+ 链接到支持混合组的 OpenSSL 3.5+ 的环境中运行。将示例 URL 替换为你的服务。私有信任根需通过 `--ca-file` 提供。

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

命令执行一次 TLS 1.3 握手，验证证书链和主机名，并输出包含协商组、耗时和有限原因代码的 JSON。它不会发送 HTTP 请求。典型的经典组结果为 `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`。DNS 失败、超时、证书无效、TLS 失败和本地运行时不适用会分别使用不同原因代码，并产生 `inconclusive` 结果。仅支持 TLS 1.2 的端点也会导致 TLS 1.3 握手结果为 inconclusive。探测器会同时提供一个混合组 X25519MLKEM768 和三个经典组。结果描述此探测路径（包括任何 TLS 终结点）上选中的组。

默认情况下，所有已成功报告的发现都返回退出码 0。添加 `--require-hybrid` 后，经典组结果返回 1，inconclusive 返回 2。输入和输出错误仍会使命令失败。指标文件会在策略退出前写入，因此 CI 可发布失败检查的证据。

### 解读探测器输出

| JSON 结果和原因 | 含义及下一步检查 |
| --- | --- |
| `hybrid / negotiated` | 此探测器协商了 X25519MLKEM768。查看 `group` 的值。 |
| `classical / negotiated` | 端点和探测器选择了所提供的经典组。检查此探测路径到达的终结点上的组策略。 |
| `inconclusive / certificate_verification` | 检查 URL 中的信任链和主机名。 |
| `inconclusive / tls_handshake` | 协商失败。仅支持 TLS 1.2 的端点是可复现的原因之一。 |
| `inconclusive / dns`、`connection_error` 或 `timeout` | 从探测主机检查名称解析、可达性和握手响应情况。 |
| `inconclusive / unsupported_runtime`、`local_tls_configuration` 或 `unrecognized_group` | 检查探测器解释器、CA 文件、组支持情况，以及可用时报告的组。 |

使用 `--require-hybrid` 时，非零退出仍可能产生完整 JSON 结果和快照。无效命令行参数会在收集证据前以退出码 2 退出。只发布本次调用写入的快照。复现命令和预期结果见[验证指南](../TESTING.md)。

## 导出现有 pytest 检查

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` 仍可指向单独且具备能力的 helper 解释器。未提供 `--pqtls-metrics-file` 时，pytest 不会发出遥测数据。提供该参数时，只有 controller 写入最终快照，其中包含 xdist worker 的计数。选择能代表实际工作负载的集成测试。如果包含原型中有意设计的回退和信任失败测试，它们也会产生相应观测。pytest 退出码仍由测试断言决定；即使握手是混合组，无关的应用断言也可能失败。

## 指标

| 指标 | 样本含义 |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | 统计上次运行中的观测数。结果为 hybrid、classical 或 inconclusive。端点检查产生一条观测；fixture 中带已完成请求的连接产生一条观测。握手失败和没有证据的 fixture 计入 inconclusive。一次混合运行可报告多种结果。 |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix 完成时间。用此 gauge 区分刚完成的检查与仍在抓取的旧快照。 |
| `pqtls_last_run_duration_seconds{service,environment,check}` | 端点检查的耗时（含连接建立），或 fixture 的 pytest 会话耗时。 |

`check` 为 `deployed_endpoint` 或 `client_fixture`。每种 service/environment/check 身份只使用一个 producer 和一个目标。需独立监控的端点使用不同的稳定服务名。指标标签不包含主机名、URL、流水线 ID、提交、用户或原始错误消息。将详细诊断保留在 JSON 作业产物中。这些样本代表合成检查和测试流量；真实终端用户的混合组采用情况需要从 TLS 终结点单独测量。

## 漂移监控

若要针对磁盘和运行时策略独立告警，请安装[可选漂移检查](../nginx/DRIFT.md)。如需为缺少运行的告警注册预期检查，请使用稳定的 `policy_drift` 身份。

## 接入 Prometheus 和 Alertmanager

要将工具包告警路由到频道并接收恢复消息，请按[可选 Slack 设置](slack/README.md)操作。

**持久运行器。** 如果主机已运行 Node Exporter，请将指标路径设为其 textfile collector 目录中的唯一 `.prom` 文件。工具会以原子方式替换文件。每个 service、environment 和 check 使用不同路径。在共享文件系统上，应对每种身份的写入进行串行化。

**临时 CI 运行器。** 随附的 [GitLab 模板](../ci/gitlab-pqtls.yml)可通过 HTTPS PUT 将每个结果发布到 Prometheus Pushgateway。未设置 `PQTLS_PUSHGATEWAY` 时，仅保留本地 CI 产物。配置运行器的网关访问权限和信任根。配置 Prometheus 抓取网关，然后加载下方规则文件。平台团队可将已安装 wheel、Python 运行时和 curl 放入共享 CI 镜像。包含模板后的作业示例：

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

在 staging 部署和晋级之间声明 `verify` 阶段。部署作业通过 dotenv report 导出 `DEPLOYED_URL`。通过平台配置提供网关 URL。适当时将 `PQTLS_ENFORCE=1` 启用为门禁。每次运行都应保持运行器网络路径和认证一致。退役时，从 inventory 规则和网关组或 textfile 中删除已停用的服务。

通过 Prometheus `rule_files` 加载 [pqtls.rules.yml](pqtls.rules.yml)。对于定期检查，复制 [expected.example.yml](expected.example.yml)，并注册实际预期的 service/environment/check 身份。将 Prometheus 接入现有 Alertmanager，并按 `severity` 和 `service` 路由告警。

| 告警 | 触发条件和运维操作 |
| --- | --- |
| `PQTLSHybridRegression` | 高优先级。同一身份在过去 24 小时内有记录为仅混合组的运行后，新鲜检查又观察到经典组。检查部署及其 TLS 配置。 |
| `PQTLSClassicalObserved` | 警告。新鲜检查观察到经典组，但没有近期已验证的基线。检查迁移覆盖范围。适用回归告警时会抑制此告警。 |
| `PQTLSCheckInconclusive` | 警告。新鲜运行包含握手失败或证据缺失。查看探测器 JSON 或 pytest 失败原因。 |
| `PQTLSCheckMissing` | 警告。预期检查连续 5 分钟没有新于 30 分钟的样本，也覆盖已注册但从未报告的检查。检查运行器、发布和抓取链路。 |

随附阈值假定大约每 10 分钟执行一次定期检查。仅在部署时运行的作业可能连续数日无输出。只有在为它安排定期运行，或根据其计划调整时间窗口时，才将其注册到缺失数据告警中。规则每次评估时，新鲜观测会清除对应状态。快照抓取可能错过两次抓取之间短暂的状态变化；CI JSON 产物会保留每次执行结果。

## 验证规则

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

场景覆盖首次经典组观测、确认回归、恢复、inconclusive 观测、过期快照和从未报告的服务。要在 Grafana 中绘制当前覆盖情况，可使用 Prometheus 表达式 `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`。检查年龄（秒）使用 `time() - pqtls_last_run_timestamp_seconds`。

参考：[Prometheus 批处理作业指标](https://prometheus.io/docs/practices/pushing/)、[告警规则](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)、[规则测试](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)。
