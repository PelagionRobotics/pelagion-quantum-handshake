# 检测配置和运行时策略漂移

当你需要确认已部署的 NGINX 监听器是否仍遵循获批 TLS 策略时，使用 `pqtls-drift`。混合组协商在优先策略和强制策略下都可能成功。此检查会将 NGINX 文件与获批指纹进行比较，并通过新 TLS 连接（包括仅经典组的 offer）测试运行中的端点。它不会发送 HTTP 请求，也不会 reload NGINX 或修正策略。

## 一次性批准基线

在检查器上安装工具包 wheel，并使用链接到支持混合组的 OpenSSL 3.5+ 的 Python 3.15+ 运行时测试。检查器需要使用与部署验证相同的 NGINX 可执行文件、主配置、prefix、权限和文件系统视图。如果实例使用自定义 prefix，请设置 `--prefix`。为你负责的监听器选择 HTTPS origin。

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

从已审核且已知良好的部署，或挂载在相同路径的等效构建中生成候选文件。审核预期策略、端点和摘要。对已知良好的监听器运行一次检查，然后将已接受的 JSON 存入版本控制或只读部署产物。替换获批文件需要运维人员单独操作。定期检查只读取获批文件。若有意变更，应先审核新的候选文件，再接受它。

JSON 包含 origin、预期配置、schema 版本，以及整个成功 `nginx -T` 输出的 SHA-256。它不包含配置转储。指纹包括主配置和被包含的配置文本、文件名及顺序。注释或无关 NGINX 指令的编辑也会触发磁盘漂移。指向的证书/密钥内容、外部环境和其他进程启动标志不在指纹范围内。配置缺失或无效会产生 inconclusive 磁盘结果。[NGINX 命令行参考](https://nginx.org/en/docs/switches.html)

## 部署后及定期运行

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

私有信任根需添加 `--ca-file /path/to/private-ca.pem`。若要检查特定副本，添加 `--connect-ip 192.0.2.10`。客户端仍会用获批 origin 的主机名执行 SNI 和证书验证。每次运行会为各 offer 选择一个目标 IP，但负载均衡器仍可能将不同 TCP 连接分配给不同后端。若要逐副本保证，请直接指定每个相关后端，并为它们使用不同指标身份和文件。此路径必须在所检查的监听器处终止 TLS。

| 磁盘 | 运行时 | 解读 |
| --- | --- | --- |
| match | match | 磁盘指纹匹配，抽样握手的行为符合预期。 |
| drift | match | 文件已更改。可能是尚未 reload 的编辑、无关编辑，或探测范围之外的行为。 |
| drift | drift | 文件已更改，且抽样握手与声明策略相矛盾。 |
| match | drift | 文件与基线匹配，但被访问的端点表现不同。检查已加载 worker、发布状态和实际 TLS 终止位置。 |
| inconclusive | any | 磁盘检查无法读取或验证配置。基线可读时，运行时证据仍可用。 |
| any | inconclusive | 探测器没有可信结果，例如连接、信任或运行时能力失败。 |

JSON 包含总体结果、彼此独立的磁盘/运行时结果，以及可用的逐 offer 证据。退出码 0 表示两项检查都匹配，1 表示至少一项确认存在差异，2 表示证据不足或调用无效。如果一项确认存在差异而另一项 inconclusive，差异结果优先。

### 运行时测试可确认的内容

两种配置都会收到一个已验证的 TLS 1.3 客户端：客户端通告混合组，但最初发送经典 key share。预期选择 X25519MLKEM768。两种配置也都会收到一个仅支持经典组的 TLS 1.3 客户端，提供 X25519、P-256 和 P-384。优先策略端点应为其服务；强制策略端点应拒绝它。强制策略还会收到 TLS 1.2 尝试。在该端点上成功完成经验证的经典组或 TLS 1.2 握手，是策略不匹配的直接证据。

对于预期拒绝，检查器会接受来自所访问路径的特定 TLS 握手失败或协议版本告警。通过检查还需要一个已验证的正向控制。超时、DNS 失败、连接关闭或证书验证失败都表示证据不足。仅凭 TLS 拒绝无法验证拒绝方身份，也无法确定具体拒绝指令。结果适用于使用这些 offer 的新完整握手，并未穷尽所有组组合、会话恢复或应用层行为。

## 告警和恢复

在现有运行器中安排检查，例如每 10 分钟一次，并在 Prometheus 中加载 `monitoring/pqtls.rules.yml`。如果需要缺失运行告警，请在现有 inventory 中为预期的 service/environment 注册 `check: policy_drift`。随附快照的新鲜度窗口为 30 分钟。使用独立于 fixture 和端点探测的指标文件。

- `PQTLSPolicyDrift` 在新鲜检查确认不匹配时触发，`dimension="disk"` 或 `dimension="runtime"`。
- `PQTLSPolicyDriftInconclusive` 报告该维度的新鲜检查缺少证据。
- `PQTLSCheckMissing` 覆盖停止生成新鲜快照的已注册检查。

[可选 Slack 路由](../monitoring/slack/README.md)可处理新增告警名称。升级时同时更新 Prometheus 规则和 Slack 片段。新鲜且匹配的运行会清除该维度的漂移状态。恢复通知也应结合新鲜度和 inconclusive 告警一起查看。

要重现编辑、reload、回滚和恢复过程，请在兼容解释器中安装 wheel，并从工具包根目录运行 `python nginx/test_drift.py --nginx /usr/sbin/nginx`。该测试只会更改临时本地 NGINX 实例。
