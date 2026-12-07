# 将工具包告警发送到 Slack

若团队希望在 TLS 告警触发和清除时都收到 Slack 消息，可启用此集成。Prometheus 评估工具包规则。Alertmanager 对通知分组，并将它们发送到与 Slack incoming webhook 关联的频道。Slack 投递独立于 NGINX 请求路径。collector、探测器和 fixture 均可在不启用 Slack 的情况下运行。

## 连接频道

1. 在工作区中的 Slack app 启用 Incoming Webhooks。选择 **Add New Webhook to Workspace**，选择目标频道并授权 app。现代 incoming webhook 与该频道绑定。[Slack incoming webhook 设置](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. 将完整 webhook URL 保存为 secret，并挂载为 Alertmanager 可读取的文件 `/run/secrets/pqtls-slack-webhook`。文件仅包含 URL。若 secret 挂载在其他位置，请修改 receiver 中的 `api_url_file`。不要将 URL 放入 Git 或 CI 产物。
3. 将 [receiver.yml](receiver.yml) 合并到现有 Alertmanager 配置的 **receivers** 列表。将示例频道名改成该 webhook 授权的频道。将 [route.yml](route.yml) 合并到 **route.routes**，置于可能匹配同一告警的既有子路由之前。两个文件都是 YAML 列表片段。[Alertmanager 配置](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. 对完整配置运行 `amtool check-config /path/to/alertmanager.yml`，然后按常规部署流程 reload Alertmanager。对于已有安装，还应使用 `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector` 检查服务标签路由。
5. 在 Prometheus 中加载工具包的[fixture 和探测器规则](../pqtls.rules.yml)和/或[实时 collector 规则](../../collector/examples/pqtls-live.rules.yml)。确保 Prometheus 将告警转发到 Alertmanager。若已有此连接，请复用它。同一主机上服务的最小 Prometheus 示例：

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

对于独立容器或机器，应使用 Prometheus 可访问的 Alertmanager 服务地址。现有静默、抑制规则和通知时段仍然适用。

## Slack 消息内容

| 来源 | 告警示例 | 消息上下文 |
| --- | --- | --- |
| 部署探测 | `PQTLSHybridRegression` | 服务、环境、检查和规则摘要 |
| 启用了指标的 pytest fixture | `PQTLSClassicalObserved` | 服务、环境、检查和规则摘要 |
| 策略漂移 | `PQTLSPolicyDrift` | 服务、环境、检查和受影响维度（disk 或 runtime） |
| 实时 NGINX collector | `PqTlsLiveClassicalShareHigh` | 如有则包含 job 和 instance，以及规则摘要 |

事件发生期间，消息标题以 `FIRING` 开头；分组清除时则以 `RESOLVED` 开头。已解决通知表示规则条件已清除，例如，它并不能证明现在所有客户端都协商混合组。

该路由匹配以 `PQTLS` 和 `PqTlsLive` 为前缀的工具包告警名称。它会等待 30 秒形成初始分组，每隔五分钟合并后续更改，并对持续告警每四小时提醒一次。运维人员可调整这些设置。`continue: true` 表示后续匹配的同级路由也会收到通知。如果某父级 receiver 仅作为回退，那么子路由匹配后会跳过父级。若现有目标也必须接收这些告警，应将其设为显式匹配的同级路由，或将 Slack 配置加入适当的现有 receiver。对合并后的路由树分别验证一个工具包告警和一个无关告警。

要禁用集成，请移除 Slack 子路由和 receiver，然后 reload。更换频道时，为新频道创建 webhook，并更新挂载的 secret 和 receiver 配置。

<a id="verify-locally"></a>

## 本地验证

确保 Alertmanager 和 amtool 可用，然后从解压后的工具包根目录运行：

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

测试会验证合并后的配置、启动真实 Alertmanager、通过 API 提交合成告警，并检查发送到本地 HTTP server 的 Slack 附件 payload。它会检查所有四种来源的 firing 和 resolved 通知，保留先前的目标，并确保无关告警不会发往 Slack。测试会缩短分组间隔，不需要 Slack 凭据。实时 Slack 投递仍需要频道 webhook 和已启用的部署。
