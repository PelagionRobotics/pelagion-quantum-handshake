# 在 NGINX HTTPS 端点启用混合密钥交换

服务负责人可通过配置终止 TLS 的 NGINX 实例，改变新连接协商的内容。应用可以使用任意语言编写。如果公共 TLS 在 CDN 或托管负载均衡器处终止，应配置该服务以改变面向客户端的连接。NGINX 源站配置仅适用于到达该源站的连接。

以下两个可选配置使用 OpenSSL 的 TLS 实现。collector 可与任一配置同时运行，也可独立运行。

| 端点策略 | 支持混合组的 TLS 1.3 客户端 | 仅支持经典组的客户端 |
| --- | --- | --- |
| [优先混合组](policies/prefer-hybrid.conf) | 完整握手时，若客户端通告 X25519MLKEM768，则优先选择它。若客户端最初只发送经典 key share，重试可能增加一个握手往返。 | 可使用允许的经典组（X25519、P-256 或 P-384）连接，具体取决于端点的协议、证书和密码套件策略。 |
| [要求混合组](policies/require-hybrid.conf) | 要求使用 TLS 1.3 和 X25519MLKEM768。该配置禁用无状态会话票据、会话缓存和早期数据。受测监听器仍会发送票据消息，尝试恢复会话时则完成了新的完整握手。通过 HTTP keep-alive，同一连接可以承载多个请求。 | TLS 握手会在 HTTP 开始前失败。TLS 1.2 客户端和只支持其他混合组的客户端也会如此。 |

**公共 API** 应先在 staging 使用优先策略。将 SDK、健康检查和网关纳入客户端兼容性测试。此配置指定了回退组列表，因此要检查依赖其他组的客户端。**由受管客户端群使用的内部 API** 可在验证这些客户端后使用强制策略。优雅 reload 后，已建立的连接可继续使用。

## 应用一个配置

1. 使用链接到支持 X25519MLKEM768 的 OpenSSL 3.5+ 的 NGINX HTTP SSL 构建。运行 `nginx -V` 检查。单独安装的 openssl 命令可能使用不同 TLS 库。随工具包的测试会运行实际 NGINX 二进制。
2. 将 `nginx/policies/` 中选定的文件复制到由部署管理的目录，例如 `/etc/nginx/pqtls/policies/`。在 HTTPS `server` 块中添加一个 include。例如：

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   强制要求时选择 `require-hybrid.conf`。在该配置层级合并重叠的 TLS 指令，确保每条只出现一次。检查继承的 `ssl_conf_command` 设置是否与组策略冲突。为强制配置使用专用 TLS 监听器，或配置并测试共享该监听器的所有虚拟主机，包括默认 server。确认应用无法通过非预期的明文或备用入口路径访问。
3. 使用 `nginx -t` 验证，按常规部署流程 reload，然后测试新连接。回滚时恢复之前的指令并重复验证和 reload。工具包中的配置默认未启用。

## 验证已部署策略

使用适当信任根运行 `pqtls-check https://your-host --require-hybrid`，确认该客户端路径可成功完成混合组握手。此正向检查在两种策略下都可能通过。要验证严格执行，还应使用仅支持经典组的客户端测试。正向与反向检查应使用相同主机名、证书验证和网络路径。在严格端点上确认 TLS 握手被拒绝。DNS 失败、TCP 拒绝或证书错误属于不同结果。

collector 会报告已完成且写入日志的请求所用组。按已测试配置，HTTP 开始前被拒绝的握手不会产生 access-log 记录。若要统计遭拒客户端的握手数，请在终结点使用握手层遥测。两种配置都不会提供后量子证书签名或应用层保护。部署时仍应维护常规证书链、身份验证和授权。

## 检测后续策略变更

使用[磁盘和运行时漂移检查](DRIFT.md)，将已审核基线与运行端点的有效行为进行比较。

## 重现本地测试

在工具包根目录中，使用支持组识别的 Python 3.15+、OpenSSL 3.5+ CLI 和兼容的 NGINX：

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

该测试会验证每份随附配置，在 loopback 上运行隔离的 NGINX，使用 RSA 和 ECDSA P-256 测试证书，验证主机名和证书信任，检查客户端协商组，并确认哪些请求到达 HTTP handler。覆盖仅支持混合组的客户端、通告混合组但最初只发送经典 key share 的客户端、仅支持经典组的 TLS 1.3 客户端以及 TLS 1.2 客户端。这些检查覆盖完整握手。生产性能、其他 TLS 终结点和 QUIC 需要单独测量。

[OpenSSL 组偏好](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS 配置](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX 虚拟服务器选择](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
