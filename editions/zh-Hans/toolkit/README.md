# pytest-pqtls

0.8.0 版新增了[实时仪表板和部署报告](visibility/README.md)。

0.7.0 版本新增[可配置重试、批处理、流式处理和持久事件队列](execution/README.md)。可内联触发具名 pytest 套件、部署探测和漂移检查，也可提交给本地 worker。现有命令仍可独立使用。

可选的 [NGINX 漂移检查](nginx/DRIFT.md)会将经审查的配置指纹与磁盘文件比较，并独立检查端点接受什么连接。它可以检测必需端点悄悄允许经典连接的情况，即使普通客户端仍协商混合组。该检查可集成现有 Prometheus 和可选 Slack 告警。

| 你要了解的问题 | 执行方式 | 证据 |
|---|---|---|
| 应用实际 HTTP 客户端能否协商 X25519MLKEM768？ | `pq_tls_server` pytest fixture。让客户端访问其 URL 并信任临时 CA。 | 已完成测试请求的组，以及 fixture 看到的失败握手。 |
| 已部署 TLS 端点会与探测器协商什么？ | 安装相同 wheel，然后运行 `pqtls-check https://your-host`。 | 一次已验证的 TLS 1.3 握手。探测器不发送 HTTP 请求。 |
| 此 NGINX 部署的客户端使用什么？ | 与 HTTPS access log 同机运行 `pqtls-collector`，并抓取 `/metrics`。 | 该 TLS 终结点按协商组类别统计的请求数。 |

设置请参阅[下方 fixture 示例](#run-the-demo)、[探测和遥测指南](monitoring/README.md)或[collector 快速入门](collector/README.md)。若要比较结果、重现套件并了解已测试限制，请使用[验证指南](TESTING.md)。

<a name="run-the-demo"></a>
## 运行演示

解压归档，进入 `pytest-pqtls` 目录并运行以下命令。最简单的环境是与 OpenSSL 3.5+ 链接、且提供混合组的 Python 3.15+。

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

PowerShell 中使用 `.venv\Scripts\Activate.ps1` 激活环境。插件通过 pytest entry point 注册。也可从源码安装：`python -m pip install .`。

预期结果是上传通过，并显示 `{'X25519MLKEM768': 1}`。若要在 POSIX shell 中对同一测试演示回归，可运行：

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

该命令有意以退出码 1 结束。上传返回 200，随后 fixture 报告观测到经典组。PowerShell 中运行 pytest 前设置 `$env:PQTLS_DEMO_CLASSICAL = "1"`，结束后用 `Remove-Item Env:PQTLS_DEMO_CLASSICAL` 删除。

## 使用应用实际的 Python 运行时

若应用使用较早版本 Python，可在应用测试环境安装 wheel，并将 helper 指向另一个具备能力的解释器。只有服务器在该解释器下运行。

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` 可为 CI 作业设置相同路径。应用解释器须为 Python 3.10+ 才能加载插件；正向演示要求它支持混合组。若运行时不支持混合组，断言失败是预期行为。可在开发机上用 `uv python install 3.15` 安装 helper，再用 `uv python find 3.15` 查询路径。

## 加入现有测试

使用应用的常规客户端和新连接。通过应用既有配置路径提供 fixture 基础 URL 和临时 CA。保留常规密钥交换设置。此例假定已有支持这些选项的客户端工厂。

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

fixture 在任意路径接受 GET 和定长 POST，并通过 HTTP/1.x 返回 `200 ok`。客户端必须能直接访问 loopback 并信任 fixture CA。需要应用专属响应、HTTP/2 或分块上传的测试需要扩展。每个 fixture 实例有自己的端口、CA、helper 和观测。它在每次响应后关闭连接并丢弃请求正文。

| 结果 | 含义 |
|---|---|
| 通过 | 至少一个请求完成，且每条观测到的含请求连接均协商目标混合组。断言返回组计数。 |
| 报告经典组 | HTTP 请求通过经典密钥交换成功。检查客户端 TLS 库及配置的组。 |
| 没有完成请求、握手错误或缺组 | fixture 没有干净证据。断言失败并说明原因。 |
| helper 设置错误 | 检查所选解释器、其链接的 OpenSSL 和可用组。 |

此测量只涵盖测试实际使用的连接。生产负载均衡器或代理可能协商不同组。临时 CA 使用传统证书签名。生产流量、后量子签名和其他应用协议需要各自检查。

## 重现原型测试

在 pytest 所用的同一环境安装额外测试依赖，然后运行：

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

测试覆盖 urllib 和 HTTPX、混合和经典客户端、混合连接、无请求、证书拒绝、设置失败及断言后的 teardown。示例使用普通客户端默认设置执行上传。重建随附 wheel：`python -m pip wheel --no-deps . -w dist`。
