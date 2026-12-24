# pytest-pqtls

Version 0.11.1 is the current release. It has the same code as 0.11.0 and adds package details for PyPI: a description, keywords, classifiers and project links. [0.11.1 release checks](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/verification/0.11.1.md). Version 0.11.0 added client certificates (mutual TLS): the probe, the drift check, `pqtls-scan-check`, the runner and the MCP server can present one, and a new `pq_mtls_server` fixture demands one from the client under test; see [the probe section](#check-an-endpoint-that-asks-for-a-client-certificate) and the [fixture section](#test-a-client-that-must-present-a-certificate). It also compares two handshakes, offers the hybrid group alone after a classical result, and names a server in a source scan only when the file shows just one. Some results change for existing checks: [what changes](#what-changes-for-existing-checks). [What is new and how it was checked](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/verification/0.11.0.md). Version 0.9.1 introduced terminal progress to the scan commands. Start with the [first-run guide](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/docs/first-run.md) or browse the [project documentation](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/docs/README.md).

Version 0.9.0 added [offline repository discovery and automatic endpoint checks](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/discovery/README.md). Run `pqtls-scan` to inventory recognized source declarations, or `pqtls-scan-check` to map them to deployment origins and collect verified handshakes.

Version 0.8.0 added a [live dashboard and deployment reports](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/visibility/README.md).

Version 0.7.0 added [configurable retries, batches, streams and a durable event queue](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/execution/README.md). Trigger named pytest suites, deployment probes and drift checks inline or submit them to a local worker. Existing commands still work on their own.

The optional [NGINX drift check](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/nginx/DRIFT.md) compares a reviewed configuration fingerprint with the files on disk and separately checks what the endpoint accepts. It detects a required endpoint silently allowing classical connections even when normal clients still negotiate hybrid. The check integrates with the existing Prometheus and optional Slack alerts.

| Start here when you need to know… | What to run | Evidence |
| --- | --- | --- |
| Can our application's actual HTTP client negotiate X25519MLKEM768? | The `pq_tls_server` pytest fixture. Point the client at its URL and trust its temporary CA. | Groups on completed test requests, plus failed handshakes seen by the fixture. |
| What will the deployed TLS endpoint negotiate with our probe? | Install the same wheel, then run `pqtls-check https://your-host`. | One verified TLS 1.3 handshake. The probe sends no HTTP request. |
| What are clients using on this NGINX deployment? | Run `pqtls-collector` alongside the HTTPS access log and scrape `/metrics`. | Request counts by negotiated group class at that TLS terminator. |

For setup, follow the [fixture example below](#run-the-demo), the [probe and telemetry guide](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/monitoring/README.md), or the [collector quick start](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/collector/README.md). To compare results, reproduce the suites, and see the tested limits, use the [validation guide](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/TESTING.md).

**Python versions.** The toolkit installs on Python 3.10 or later, and the project's CI runs the test suite on Python 3.10 to 3.15. Measuring a negotiated group needs Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. On an older interpreter the probe reports an inconclusive result with the reason `unsupported_runtime`, and the fixture can [start its TLS helper on a separate interpreter](#use-your-applications-actual-python-runtime). [Test counts and coverage](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/TESTING.md#what-the-suite-contains)

## Run the demo

From the `pytest-pqtls` directory of the matching source checkout, set `PQTLS_WHEEL` to the path of a reviewed wheel and verify its SHA-256 against the reviewed checksum. Do not select a candidate by filename alone or use an archived wheel as the current installer. The simplest setup uses a Python 3.15+ installation linked to OpenSSL 3.5+ with the hybrid group available.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
: "${PQTLS_WHEEL:?Set the path to the reviewed wheel}"
python -m pip install "$PQTLS_WHEEL"
python -m pytest -q -s examples/test_upload.py
```

For offline installation, use the reviewed wheelhouse and full hash-pinned requirements for your profile rather than letting pip select artifacts from an index. See the [release inventory and rebuild recipe](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/docs/milestones/m02f2dc0b/release-inventory.md). In PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` and install the verified wheel with `python -m pip install "$env:PQTLS_WHEEL"` for the offline tooling lane, using the reviewed offline requirements when network access is unavailable. The plugin registers through its pytest entry point. For source development, `python -m pip install .` installs the package from the current checkout.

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

### Test a client that must present a certificate

This fixture is new in 0.11.0. The 0.10.1 wheel and earlier wheels do not have it.

For a service that demands a client certificate, use the `pq_mtls_server` fixture, next to `pq_tls_server`. It exposes `url`, `ca_file`, `client_cert_file` and `client_key_file`; the last two are `None` on `pq_tls_server`. The client certificate comes from a separate client CA, and the key is test material in the fixture's temporary directory, removed with it. The [example](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/examples/test_upload_mtls.py) loads the certificate into a standard-library client:

```python
def test_upload_with_client_certificate(pq_mtls_server):
    status = upload_document(pq_mtls_server.url, pq_mtls_server.ca_file, pq_mtls_server.client_cert_file,
                             pq_mtls_server.client_key_file, b"example")
    assert status == 200
    print(pq_mtls_server.assert_hybrid_key_exchange())
```

A client that presents no certificate, an untrusted one or an expired one makes `assert_hybrid_key_exchange()` fail with a message such as `Refused client handshakes: {'no client certificate': 1}`. The causes are named `no client certificate`, `untrusted client certificate` and `expired client certificate`. In the fixture's metrics such a handshake counts as `refused`.

## Check an endpoint that asks for a client certificate

Some endpoints ask the client for a certificate. `pqtls-check` (HTTPS only) and `pqtls-drift check` can present one.

These options and the `refused` result are new in 0.11.0. The 0.10.1 wheel and earlier wheels do not have them.

```sh
pqtls-check https://your-host --ca-file ca.pem --require-hybrid \
  --client-cert client.pem --client-key client.key
```

- `--client-cert FILE` and `--client-key FILE` are required together. Both are PEM, and each must be a regular file. For a combined PEM file, give the same file to both.
- `--client-key-passphrase-env NAME` is for an encrypted key. `NAME` is the name of an environment variable that holds the passphrase. The passphrase can come only from the environment, never from a command-line argument.

The other protocols of `pqtls-check` (`ssh`, `smtp`, `imap`, `pop3` and `postgres`) reject these options. `pqtls-drift baseline` does not take them. The [runner](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/execution/README.md), [`pqtls-scan-check`](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/discovery/README.md) and the [MCP server](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/discovery/MCP.md) take the same files in their own configuration.

A valid certificate, from a server that asks for one:

```json
{"result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768", "client_certificate": "presented", "duration_seconds": 0.004092}
```

No certificate, from a server that demands one in the handshake. The exit code is 3:

```json
{"result": "refused", "reason": "client_certificate_required", "group": "X25519MLKEM768", "alert": "certificate_required", "duration_seconds": 0.003454}
```

Both samples are real output of the probe against a Python `ssl` server on loopback.

| Report | Meaning |
| --- | --- |
| `refused / client_certificate_required` | No certificate was sent. The TLS handshake completed, and the server then refused this client with a TLS alert: `certificate_required`, `bad_certificate` or `certificate_unknown`. |
| `refused / client_certificate_rejected` | A certificate was sent. The handshake completed, and the server then refused it with one of the alerts `certificate_required`, `certificate_expired`, `unknown_ca`, `bad_certificate`, `unsupported_certificate`, `certificate_revoked`, `certificate_unknown`, `access_denied` or `decrypt_error`. |
| `hybrid` or `classical`, with `client_certificate: "presented"` | The server asked for a certificate and the probe sent it. The probe saw no refusal at the TLS level. This does not mean the server accepted the certificate. |
| `hybrid` or `classical`, with `client_certificate: "not_sent"` | The server did not ask, or it asked but accepts no signature algorithm of this key. The report cannot tell the two apart. |
| `inconclusive` with a local reason | The probe could not use the certificate or key, so it makes no connection and the check is not retried. The reasons are `client_certificate_unreadable`, `client_key_unreadable`, `client_key_encrypted` (an encrypted key and no passphrase variable), `client_key_passphrase_unset` (the named variable is not set or is empty), `client_key_passphrase_rejected`, `client_key_mismatch` and `client_credentials_invalid`. |
| `inconclusive / closed_after_handshake` | The handshake completed, and the server had asked for a client certificate. The connection then ended before the probe had the server's verdict: it was closed or reset, or it ended with an alert that refuses nothing. The report still carries the negotiated `group`. With retries allowed the check is tried again, like a connection that never opened. It is never counted as `hybrid` or `classical`. |

`refused` is a fourth result, next to `hybrid`, `classical` and `inconclusive`. It means the server refused the client's certificate after a completed TLS handshake. It is not a refused TCP connection, which stays `inconclusive` with the reason `connection_error`. That reason means no connection was made, or the connection was reset before the handshake completed. `tls_handshake` means the handshake failed at the TLS level, or the server closed the connection before it completed. Neither is used for a connection that ends after a completed handshake: that is `closed_after_handshake`, and it covers any other alert after the handshake too.

A `refused` report still carries the `group` that was negotiated. TLS 1.3 settles the key exchange before the server checks the client, so that group is a real observation. The server refused the client, and the refusal is not a statement about its key exchange. The report also carries `alert`, the server's TLS alert in lower case.

Without the new options, and against a server that does not refuse, the report has the same keys as before. With `--require-hybrid` the exit codes are 0 for hybrid, 1 for classical, 2 for inconclusive and 3 for refused. Without it a completed probe exits 0, `refused` included, unless `--fail-on-drift` is given: the [comparison of two runs](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/monitoring/README.md#compare-two-runs) can then exit 4 or 2. A report, a metrics file or a handshake record that cannot be written exits 2 in every case.

**What the probe waits for.** A server that asked for no client certificate cannot refuse one, so the probe reports its result at once, as 0.10.1 does. When the server did ask, the probe sends nothing after the handshake and waits for the server's verdict. The wait ends at once when the server sends a session ticket or data. The NGINX and the Python `ssl` servers in the tests send session tickets by default. Against a server that stays silent it lasts `max(1 second, 4 x the TLS handshake time)`, and never longer than `--timeout`. This applies to every HTTPS check, whether or not it has a client certificate to send, and to each `pqtls-drift` offer. The probe sees the server's request among the handshake messages, which it reads the same way for the [handshake record](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/monitoring/README.md#compare-two-runs). It reads them only until the server has said whether it asks for a certificate: up to the server's Finished in TLS 1.3 and its ServerHelloDone in TLS 1.2. The server's verdict comes after that point and is read like any other data. On a runtime where it cannot read them it waits after every handshake. Measured on loopback on 2026-12-15 (median of 15 runs), `duration_seconds` was about 0.003 s against a server that asks and issues session tickets, about 1.00 s against one that asks and issues none, and about 0.003 s against one that does not ask and issues none. Version 0.10.1 and earlier have no such wait.

**What the probe cannot see.** A server that completes the handshake and refuses later, at the HTTP level, is not visible to the probe, which sends no HTTP request. NGINX with `ssl_verify_client` works this way: the [measured results](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/nginx/README.md#require-client-certificates-with-nginx) show the negotiated group for every client. A refusal that arrives after the wait above is not seen either. On Windows one more refusal can be lost. When a server sends its alert and then resets the connection, Windows discards the alert if the probe has not read it yet. The probe then reports `inconclusive / closed_after_handshake`. The group of the handshake is in that report, and the result is never `hybrid` or `classical`. Measured on Windows 11 on 2026-12-15 with CPython 3.15.1 and OpenSSL 3.5.9, on loopback against Python `ssl` servers with and without session tickets: 36 of 360 refusals read this way when the probe ran inside the server's own process, and 3 of 180 when `pqtls-check` ran as a process of its own. `--retries` tries a `closed_after_handshake` again. The [limitations](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/LIMITATIONS.md) list these and the other limits.

**Key handling.** The toolkit does not read the private key itself; OpenSSL reads the file, and loading never prompts on a terminal. Every loading failure becomes one of the fixed reason codes above, and no exception text from loading is printed. File paths and the name of the passphrase variable can appear in output. File contents and the passphrase value do not: the tests plant markers in the key files and the passphrase and check that they are absent from standard output and error, metrics files, SARIF, runner events, the runner's queue database, MCP responses and every file a command wrote. A command refuses to start when its `--metrics-file`, the `--write-handshake` file of `pqtls-check`, or the file named by `SSLKEYLOGFILE`, is the certificate or key file, also through a symlink, a hard link or `..`. `pqtls-drift` makes the check of its metrics file when it writes the file, as it does for its other protected inputs. With or without a client certificate, `pqtls-check`, `pqtls-drift check` and `pqtls-scan-check` also refuse to start when `SSLKEYLOGFILE` names another file of the run: the CA, retry, baseline or deployment targets file, the metrics file or handshake record, the file that `SSL_CERT_FILE` names, or for the drift check [a file of the NGINX setup](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/nginx/DRIFT.md). OpenSSL would append TLS session secrets to that file. `SSLKEYLOGFILE` pointing anywhere else works as before: Python writes the TLS session secrets of the connections there, including connections that used the client certificate. It does not contain the private key or the passphrase.

### What changes for existing checks

Three things change for a check that passes none of the new options. They arrive with 0.11.0. Each row was measured on loopback on 2026-12-15, with the 0.10.1 wheel and with the source that became 0.11.0:

| The server | 0.10.1 | 0.11.0 |
| --- | --- | --- |
| Demands a client certificate in the handshake, and the check sends none | `hybrid`, exit 0 | `refused / client_certificate_required`, with exit 3 under `--require-hybrid`. A [managed job](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/execution/README.md) exits 3 even when its probe only reports. |
| Asks for a client certificate, sends no session ticket and closes the connection right after the handshake | `hybrid`, exit 0 | `inconclusive / closed_after_handshake` with the negotiated `group`, and exit 2 under `--require-hybrid`. |
| Asks for a client certificate, sends no session ticket and stays silent | The same result, in about 0.003 s | The same result, in about 1.00 s. This is the wait described above, and it cannot be turned off. |

A server that asks for no client certificate reads the same with both versions, in about 0.003 s, also when it sends no session ticket, and also when it closes the connection right after the handshake.

For the first row, give the check the certificate with `--client-cert` and `--client-key`, and it reads `hybrid` or `classical` again. The `refused` report still carries the group. NGINX with either shipped policy sends session tickets, so the third row does not apply to it: measured on 2026-12-14, the probe took 0.003 s with both versions.

Two more changes are about the command line and not the server. When `--metrics-file` names the file that `--ca-file` or `--retry-config` names, or the file that `SSL_CERT_FILE` or `SSLKEYLOGFILE` names in the environment, the check stops with exit 2 before it connects. 0.10.1 wrote the snapshot over that file and exited as it would have without the clash: 0 for a hybrid result, and 0 for every result without `--require-hybrid`. And when `SSLKEYLOGFILE` names an input of the run, such as the CA, retry or baseline file, `pqtls-check`, `pqtls-drift check` and `pqtls-scan-check` stop with exit 2 before they connect. 0.10.1 appended the TLS session secrets of its connections to that file and reported its result as usual.

Five changes make a run stop, or ask for a closer look, where 0.10.1 reported a success it could not know:

- **Source scan.** `pqtls-scan-check` names the destination of a call only when the call [can go to no other server](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/discovery/README.md#when-a-destination-stays-unresolved). 0.10.1 could name and test the wrong one. The scan also reports calls through an attribute, such as `self.client.get(...)`, which 0.10.1 left out. A project that passed `--require-hybrid` can now exit 2.
- **Queue.** `pqtls-run` stops with exit 2 when `--queue` is empty or `:memory:`. 0.10.1 ran the checks at once or lost the jobs.
- **Metrics.** An empty `--metrics-file` stops `pqtls-check` and `pqtls-drift check` with exit 2, and an empty `--pqtls-metrics-file` stops pytest with exit 4. 0.10.1 wrote no metrics and did not say so.
- **Certificate authority.** An empty `--ca-file` stops `pqtls-check`, `pqtls-drift check` and `pqtls-scan-check` with exit 2. 0.10.1 trusted the certificate authorities of the system instead and did not say so.
- **Report.** `pqtls-report` shows a probe or drift section as `Incomplete` when its JSON [contradicts the metrics or itself](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/visibility/README.md#html-and-json-per-deployment). 0.10.1 showed the result as verified.

## Create a deployment report

Point `pqtls-report` at a directory of saved evidence and give it a new output directory.

```sh
pqtls-report --service orders --environment local --deployment demo \
  --artifacts ./evidence --output ./deployment-report
```

Core reporting writes `report.html` and `report.json`. Missing evidence stays explicit in the report. The supported package does not need ReportLab and does not generate PDFs. Historical PDFs remain archived. The live Grafana showcase is [separate and opt-in](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/pytest-pqtls/visibility/README.md).

## Reproduce the prototype tests

Install the extra test dependencies into the same environment as pytest, then run:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

The tests cover urllib and HTTPX, hybrid and classical clients, mixed connections, no requests, certificate rejection, setup failures and teardown after an assertion. The example runs the upload with normal client defaults. Use the reviewed inputs and scratch output in the [rebuild recipe](https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/docs/milestones/m02f2dc0b/release-inventory.md) for a candidate build. Do not overwrite the historical wheels in `dist/`.
