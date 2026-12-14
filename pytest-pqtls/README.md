# pytest-pqtls

Version 0.10.1 is the current release. It is a fix release: the probe, the drift checker and the scan commands exit 2 when their report cannot be written to stdout, the scan commands exit 2 on an unexpected error, the scanner reports a file it cannot parse and carries on, the report keeps a classical fixture result when pytest exits 1, and the runner rejects abbreviated forms of its reserved retry options. [What changed and how it was checked](../verification/0.10.1.md). Version 0.9.1 introduced terminal progress to the scan commands. Start with the [first-run guide](../docs/first-run.md) or browse the [project documentation](../docs/README.md).

Version 0.9.0 added [offline repository discovery and automatic endpoint checks](discovery/README.md). Run `pqtls-scan` to inventory recognized source declarations, or `pqtls-scan-check` to map them to deployment origins and collect verified handshakes.

Version 0.8.0 added a [live dashboard and deployment reports](visibility/README.md).

Version 0.7.0 added [configurable retries, batches, streams and a durable event queue](execution/README.md). Trigger named pytest suites, deployment probes and drift checks inline or submit them to a local worker. Existing commands still work on their own.

The optional [NGINX drift check](nginx/DRIFT.md) compares a reviewed configuration fingerprint with the files on disk and separately checks what the endpoint accepts. It detects a required endpoint silently allowing classical connections even when normal clients still negotiate hybrid. The check integrates with the existing Prometheus and optional Slack alerts.

| Start here when you need to know… | What to run | Evidence |
| --- | --- | --- |
| Can our application's actual HTTP client negotiate X25519MLKEM768? | The `pq_tls_server` pytest fixture. Point the client at its URL and trust its temporary CA. | Groups on completed test requests, plus failed handshakes seen by the fixture. |
| What will the deployed TLS endpoint negotiate with our probe? | Install the same wheel, then run `pqtls-check https://your-host`. | One verified TLS 1.3 handshake. The probe sends no HTTP request. |
| What are clients using on this NGINX deployment? | Run `pqtls-collector` alongside the HTTPS access log and scrape `/metrics`. | Request counts by negotiated group class at that TLS terminator. |

For setup, follow the [fixture example below](#run-the-demo), the [probe and telemetry guide](monitoring/README.md), or the [collector quick start](collector/README.md). To compare results, reproduce the suites, and see the tested limits, use the [validation guide](TESTING.md).

**Python versions.** The toolkit installs on Python 3.10 or later, and the project's CI runs the test suite on Python 3.10 to 3.15. Measuring a negotiated group needs Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. On an older interpreter the probe reports an inconclusive result with the reason `unsupported_runtime`, and the fixture can [start its TLS helper on a separate interpreter](#use-your-applications-actual-python-runtime). [Test counts and coverage](TESTING.md#what-the-suite-contains)

## Run the demo

From the `pytest-pqtls` directory of the matching source checkout, set `PQTLS_WHEEL` to the path of a reviewed wheel and verify its SHA-256 against the reviewed checksum. Do not select a candidate by filename alone or use an archived wheel as the current installer. The simplest setup uses a Python 3.15+ installation linked to OpenSSL 3.5+ with the hybrid group available.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
: "${PQTLS_WHEEL:?Set the path to the reviewed wheel}"
python -m pip install "$PQTLS_WHEEL"
python -m pytest -q -s examples/test_upload.py
```

For offline installation, use the reviewed wheelhouse and full hash-pinned requirements for your profile rather than letting pip select artifacts from an index. See the [release inventory and rebuild recipe](../docs/milestones/m02f2dc0b/release-inventory.md). In PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` and install the verified wheel with `python -m pip install "$env:PQTLS_WHEEL"` for the offline tooling lane, using the reviewed offline requirements when network access is unavailable. The plugin registers through its pytest entry point. For source development, `python -m pip install .` installs the package from the current checkout.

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
| Evidence unavailable | The helper exited, its evidence could not be read, or accepted work was incomplete or did not settle in time. Previous hybrid observations do not make the assertion pass. |
| Helper setup error | Check the selected interpreter, its linked OpenSSL and the available groups. |

The assertion and metrics teardown wait up to five seconds for connections already recorded as accepted when they read the first snapshot. They do not wait for later accepts or for an idle listener. A TLS handshake alone is not a completed request. `observed_groups` is a non-waiting snapshot of completed requests, including when you hold a socket open. If evidence becomes unavailable, metrics retain the last readable counts and record an inconclusive outcome.

This measures the connections exercised by the test. A production load balancer or proxy can negotiate a different group. The temporary CA uses conventional certificate signatures. Production traffic, post-quantum signatures, and other application protocols require their own checks.

## Create a deployment report

Point `pqtls-report` at a directory of saved evidence and give it a new output directory.

```sh
pqtls-report --service orders --environment local --deployment demo \
  --artifacts ./evidence --output ./deployment-report
```

Core reporting writes `report.html` and `report.json`. Missing evidence stays explicit in the report. The supported package does not need ReportLab and does not generate PDFs. Historical PDFs remain archived. The live Grafana showcase is [separate and opt-in](visibility/README.md).

## Reproduce the prototype tests

Install the extra test dependencies into the same environment as pytest, then run:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

The tests cover urllib and HTTPX, hybrid and classical clients, mixed connections, no requests, certificate rejection, setup failures and teardown after an assertion. The example runs the upload with normal client defaults. Use the reviewed inputs and scratch output in the [rebuild recipe](../docs/milestones/m02f2dc0b/release-inventory.md) for a candidate build. Do not overwrite the historical wheels in `dist/`.
