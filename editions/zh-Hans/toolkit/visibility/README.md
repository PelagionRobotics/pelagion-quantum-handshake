# 仪表板和部署报告

## 实时 Grafana 仪表板

在装有 Docker Compose 和 Python 3 的 Linux 主机上，从解压后的工具包运行 `sh visibility/start.sh`。使用 `visibility/.env` 中的初始密码以 `admin` 登录。打开 **TLS migration evidence**：`http://127.0.0.1:3000/d/pqtls-overview`。启动脚本会在 loopback 上配置 Grafana、Prometheus 和 textfile exporter。请妥善保管环境文件。持久卷会保留 Grafana 和 Prometheus 数据。要停止整个服务栈，请在 visibility 目录运行 `docker compose stop`。

在同一主机上与 NGINX 一起启动 Rust collector。其默认抓取地址为 `127.0.0.1:9469`。在 `visibility/prometheus/collectors.json` 设置 service/environment 标签，并在 `visibility/prometheus/expected.rules.yml` 设置预期检查。将 fixture、endpoint 和 drift 快照写入 `visibility/snapshots/` 下不同的 `.prom` 文件，或在启动前将 `PQTLS_SNAPSHOT_DIR` 设为已有且可读的目录。创建快照时使用相同的 service 和 environment。编辑规则后重启 Prometheus。示例 inventory 使用 uploads-api/staging。

仪表板涵盖 fixture 和端点观测、磁盘/运行时漂移、证据时效、实时流量、经典组占比、来源/抓取健康状况和缺少的预期检查。面板需要配置来源提供证据。对于现有 Grafana 实例，请从此目录导入 `grafana/dashboards/pqtls.json`，配置 UID 为 `pqtls-prom` 的 Prometheus 数据源，并将抓取作业和 inventory 规则合并到 Prometheus。所提供 compose 设置中的 loopback URL 假定使用 Linux host networking。

## 每次部署生成 HTML 和 PDF

安装含 ReportLab 的 reports extra wheel。在新建证据目录中收集同一部署的下列文件。保留原始进程退出码，包括失败检查的退出码。所有来源均可选；省略情况会显示在两份报告中。

| 来源 | 输入文件 |
|---|---|
| Fixture | pytest 生成的 `fixture.prom` 和包含 pytest 退出码的 `fixture.exit` |
| 端点探测 | `probe.prom` 和 `probe.exit`；可选的 stdout 文件 `probe.json` |
| 漂移检查 | `drift.prom` 和 `drift.exit`；可选的 stdout 文件 `drift.json` |
| Collector | 从目标 collector 成功抓取一次得到的 `collector.prom`，以及包含其采集时间（Unix 秒）的 `collector.time` |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

可在浏览器打开 `report.html`，分享 `report.pdf`，或检查 `report.json`。输出目录必须是新目录。已完成的报告可能显示证据缺失、过期或不完整。报告命令的状态表示产物生成情况；流水线策略取决于原始检查状态。默认新鲜度窗口为 1,800 秒。设置 `--max-age` 可更改窗口，设置 `--since` 可要求证据是在指定部署时间戳之后收集。Collector 计数覆盖当前进程生命周期；要查看流量变化，请使用 Grafana 时间窗口面板。

在 GitLab 中，对继承随附 `.pqtls-check` 模板的作业设置 `PQTLS_REPORTS=1`，并在运行器镜像中安装 reports extra。作业会在保留的 `pqtls-result/` 产物下写入 HTML、PDF 和 JSON。设置 `PQTLS_EXTRA_EVIDENCE`，指向同一部署中可信 fixture、drift 和 collector 作业的产物目录。作业会自行获取端点证据。模板和示例报告不会向外部工作区发送消息。
