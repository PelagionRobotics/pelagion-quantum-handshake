# pytest-pqtls

Version 0.8.0 adds a [live dashboard and deployment reports](visibility/README.md).

Version 0.7.0 added [configurable retries, batches, streams and a durable event queue](execution/README.md). Trigger named pytest suites, deployment probes and drift checks inline or submit them to a local worker. Existing commands still work on their own.

The optional [NGINX drift check](nginx/DRIFT.md) compares a reviewed configuration fingerprint with the files on disk and separately checks what the endpoint accepts. It detects a required endpoint silently allowing classical connections even when normal clients still negotiate hybrid. The check integrates with the existing Prometheus and optional Slack alerts.

| Start here when you need to know… | What to run | Evidence |
| --- | --- | --- |
| Can our application's actual HTTP client negotiate X25519MLKEM768? | The `pq_tls_server` pytest fixture. Point the client at its URL and trust its temporary CA. | Groups on completed test requests, plus failed handshakes seen by the fixture. |
| What will the deployed TLS endpoint negotiate with our probe? | Install the same wheel, then run `pqtls-check https://your-host`. | One verified TLS 1.3 handshake. The probe sends no HTTP request. |
| What are clients using on this NGINX deployment? | Run `pqtls-collector` alongside the HTTPS access log and scrape `/metrics`. | Request counts by negotiated group class at that TLS terminator. |

For setup, follow the [fixture example below](#run-the-demo), the [probe and telemetry guide](monitoring/README.md), or the [collector quick start](collector/README.md). To compare results, reproduce the suites, and see the tested limits, use the [validation guide](TESTING.md).

## Run the demo

Extract the archive, open the `pytest-pqtls` directory and run these commands. The simplest setup uses a Python 3.15+ installation linked to OpenSSL 3.5+ with the hybrid group available.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

In PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`. The plugin is registered through its pytest entry point. Installation from source is also available with `python -m pip install .`.

The expected result is a passing upload and `{'X25519MLKEM768': 1}`. To demonstrate a regression in the *same* test on a POSIX shell, run:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

This command intentionally exits with code 1. The upload returns 200, then the fixture reports the observed classical group. On PowerShell set `$env:PQTLS_DEMO_CLASSICAL = "1"` before running pytest and remove it afterward with `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## Use your application's actual Python runtime

If the app uses an earlier Python version, install the wheel in the app's test environment. Point the helper at a separate capable interpreter. Only the server runs under that interpreter.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` sets the same path for a CI job. The app interpreter can load the plugin on Python 3.10+ and must support the hybrid group for the positive demo to pass. If your app runtime lacks hybrid support, a failing assertion is the expected result. One way to provision the helper on a development machine is `uv python install 3.15`, then use the path from `uv python find 3.15`.

## Add it to an existing test

Use your application's normal client and a fresh connection. Supply the fixture's base URL and temporary CA through the same configuration paths your application already uses. Keep its usual key-exchange settings. This example assumes an existing client factory with those options.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

The fixture accepts GET and fixed-length POST on any path and returns `200 ok` over HTTP/1.x. Clients must be able to reach loopback directly and trust the fixture CA. Tests needing an application-specific response, HTTP/2, or chunked uploads will need an extension. Each fixture instance has its own port, CA, helper and observations. It closes the connection after each response and discards request bodies.

| Result | Meaning |
| --- | --- |
| Pass | At least one request completed and every observed request-bearing connection negotiated the target hybrid group. The assertion returns group counts. |
| Classical group reported | The HTTP request worked using classical key exchange. Check the client TLS library and configured groups. |
| No completed request, handshake error or missing group | The fixture lacks clean evidence. The assertion fails and reports the reason. |
| Helper setup error | Check the selected interpreter, its linked OpenSSL and the available groups. |

This measures the connections exercised by the test. A production load balancer or proxy can negotiate a different group. The temporary CA uses conventional certificate signatures. Production traffic, post-quantum signatures, and other application protocols require their own checks.

## Reproduce the prototype tests

Install the extra test dependencies into the same environment as pytest, then run:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

The tests cover urllib and HTTPX, hybrid and classical clients, mixed connections, no requests, certificate rejection, setup failures and teardown after an assertion. The example runs the upload with normal client defaults. To rebuild the included wheel, run `python -m pip wheel --no-deps . -w dist`.
