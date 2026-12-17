# TLS toolkit validation guide

Run `python -m pytest -q tests/test_discovery.py` for repository discovery, deployment mapping and real loopback hybrid, classical and untrusted-certificate cases. The tests use small source fixtures for each framework. The [command guide](discovery/README.md) defines inventory coverage and CI exit codes.

## How to read the three measurements

| Tool | Where the observation comes from | A positive result means | An example it cannot establish |
| --- | --- | --- | --- |
| `pq_tls_server` | Server-side group on GET or fixed-length POST requests that complete against a temporary loopback server. | At least one request completed, all its observed groups were X25519MLKEM768, and the fixture recorded no handshake error. | Whether the production CDN uses that group. |
| `pqtls-check` | One certificate- and hostname-verified TLS 1.3 handshake, initiated by the probe. | The endpoint selected X25519MLKEM768 from the probe's offer on that network path. | Whether an application's client makes the same offer or its HTTP request succeeds. |
| `pqtls-collector` | Dedicated access-log records at the NGINX TLS terminator. | Each `hybrid` increment represents one HTTPS request whose recorded group matched the collector's hybrid allowlist. `pqtls_live_session_requests_total` separates requests on resumed sessions, where the group can refer to an earlier handshake. | The number of unique clients or handshakes, or traffic on an unobserved CDN leg. |

**Example:** The fixture and probe can both report hybrid while the collector counts classical requests. Both tests used hybrid-capable clients. Other clients reaching the same terminator can negotiate X25519. Check the observed network leg and the client population before treating the measurements as conflicting.

The fixture and probe target X25519MLKEM768. The collector also recognizes SecP256r1MLKEM768 and SecP384r1MLKEM1024, plus the hex ID of each of the three hybrid groups. Missing evidence stays visible as `inconclusive` in the Python tools and as separate `missing`, `unknown`, or invalid-record metrics in the collector, depending on what the log contained.

## Cases you can reproduce

| Component and case | Expected evidence | How it was exercised |
| --- | --- | --- |
| Fixture, GET with query, empty POST, and 140,000-byte POST | Two new connections in each case produce two hybrid observations. The large body spans multiple reads. | Application HTTP client → real loopback TLS helper. |
| Fixture, HTTP rejection | PUT and chunked upload receive 501. A negative Content-Length receives 400. Each leaves no completed-request evidence. A subsequent valid upload contributes one observation. | Standard-library HTTPS client and helper. |
| Fixture, failed or idle TLS | A TLS-1.2-only client leaves a handshake error. A successful handshake with no HTTP request adds no group observation. A pytest session with an idle fixture exports one inconclusive outcome. | Real TLS, plus a separate pytest invocation and metrics-file check. |
| Fixture, mixed groups and parallel clients | HTTP success can coincide with a classical group and a failing hybrid assertion. Parallel worker observations are aggregated once. | Existing urllib/HTTPX and pytest-xdist regressions. |
| Probe, classical server | The default mode emits classical JSON and exits 0. Enforcement emits the same observation and exits 1. Verified successful probes send no HTTP bytes, even with a path in the URL. | CLI subprocess against a local TLS server. |
| Probe, wrong hostname, untrusted chain, TLS-1.2-only server | Wrong name and untrusted chain report `certificate_verification`. A TLS version mismatch reports `tls_handshake`. Enforcement exits 2. | Local certificates, real TLS handshakes and a metrics-file check. |
| Probe, refused TCP connection, stalled TLS, missing CA file | Reports `connection_error`, `timeout`, or `local_tls_configuration` respectively. The snapshot contains one inconclusive measurement and zero positive measurements. | Reserved loopback port, silent local listener, or absent local CA file. |
| Probe, connection that ends during the handshake | A reset reports `connection_error` and a close reports `tls_handshake`. Neither report has a group, and enforcement exits 2. | Local listener that reads the ClientHello and then resets or closes the connection. |
| Probe, client certificate | A valid certificate gives `hybrid` with `client_certificate: "presented"` and exit 0. No certificate, an expired one and one from a CA the server does not trust give `refused` with the alerts `certificate_required`, `certificate_expired` and `unknown_ca`, and exit 3 with `--require-hybrid`. A server that asks for no certificate gives `not_sent`. A missing key file, or an encrypted key without a passphrase variable, is `inconclusive` and makes no connection. | Python `ssl` servers on loopback in three modes (demands a certificate in the handshake; asks and refuses at the HTTP level; asks for none), with valid, expired, not-yet-valid, untrusted, RSA and encrypted-key client certificates. |
| Probe, late or missing verdict | A refusal that arrives late but inside the probe's wait is `refused`. One that arrives after the wait is not seen, and neither is a refusal at the HTTP level: the report shows the negotiated group. A server that asked for a client certificate, sends no session ticket and closes or resets right after the handshake gives `inconclusive` with `closed_after_handshake` and the negotiated group, never `hybrid`. A server that asked for none is not waited for: it gives its result at once, also when it closes right after the handshake. | A relay that delays the refusal, a Python server that refuses at the HTTP level, and servers that close or reset right after the handshake, with and without a certificate request. |
| Fixture, client certificate | A client with no certificate, an untrusted one or an expired one makes `assert_hybrid_key_exchange()` fail and name the cause. The handshake counts as `refused` in the fixture's metrics. | `pq_mtls_server` and its tests in `tests/test_fixture_mtls.py`. |
| Probe, invalid arguments | Invalid URL, credentials in URL, invalid port, nonpositive or nonfinite timeout, and invalid metric labels fail before a connection. A pre-existing snapshot is preserved. | CLI parser with a connection sentinel. |
| Probe, DNS, IPv6 URL parsing, and older interpreter | Resolver failure maps to `dns`. A bracketed IPv6 URL passes the expected host and port. Missing group inspection produces `unsupported_runtime`. | Resolver and connection stubs for deterministic tests. Python 3.12 also exercises the actual runtime capability check. IPv6 networking was outside this run. |
| Probe, comparing two runs | A written handshake holds the group, the cipher suite, the server's two extension orders and a digest of the probe's own ClientHello. An unchanged server reports `none`. A server that still agrees on X25519MLKEM768 but now prefers a classical group reports `server_changed` in its EncryptedExtensions while the result stays hybrid, and `--fail-on-drift` exits 4. A classical-only server changes the group and the retry flag, and `--require-hybrid` still exits 1. The same probe under an OpenSSL configuration that offers other cipher suites reports `client_changed`, with the server's other cipher suite under `unattributed`. A record that differs only in the probe's Python or OpenSSL version compares as `none` and names both versions under `client_runtime`, and a server that changed across such an update still reports `server_changed` and exits 4. Values that one run could not read report `incomplete`, and a differing server reply is not blamed on the server when the probe's own ClientHello was unread. A missing, unreadable, invalid or other-target file and a run without a handshake report `not_comparable`. A damaged hello message leaves its values unknown and does not fail the handshake. A failed write, including a path that names no file, exits 2 whatever the result. `pqtls-run` reads both comparison exit codes. `pqtls-report` accepts exit 4 for a changed server and shows exit 2 beside a hybrid result as `Incomplete`. | CLI subprocess against one loopback TLS server whose settings change between runs, plus hand-built hello messages, written files, and evidence files for the runner and the report. Run under pytest on 2026-12-09 from the source tree with Python 3.15.3 and OpenSSL 3.5.10. The server was Python's own TLS server: no load balancer or CDN took part. On Python 3.12 and 3.10 the loopback cases are skipped, because the `ssl` module of those versions cannot select or report a TLS group. Separately, four consecutive runs against each of two public HTTPS sites compared as `none` from one network path on 2026-12-07, seconds apart. The probe was changed after that day, and those runs were not repeated. |
| Collector, source lifecycle | Follows new entries by default, replays a file with `--from-start`, resets counters on restart, reads a log created after startup, and drains late writes to the previous log during rotation. | Release executable with real temporary files and HTTP scrapes. |
| Collector, parsing and labels | Splitting a representative byte stream at every possible boundary gives the same totals. A 512-byte record is accepted, a 513-byte record increases the invalid count once, and the next valid line is counted. Unknown values stay in one series. | Rust unit tests, including malformed records and invalid UTF-8. |
| Collector, fresh and resumed sessions | A record with the reuse flag is counted in the request total and under `session="fresh"` or `session="resumed"`. A record in the earlier format is counted in the request total only. Any other flag value increases the invalid count. Splitting the byte stream at every boundary gives the same split. | Rust unit tests, and the executable built from source with real temporary files and HTTP scrapes, on 2026-12-09 with Rust 1.100.1. No NGINX takes part in these. The live case ran with this format the same day, when it sent no request on a resumed session: a one-off script sent one for each class, on TLS 1.3 with the unbuffered log mode. Since 2026-12-14 the live case sends two requests on a resumed hybrid session itself, in both log modes: see the [collector measurements](collector/README.md#build-and-reproduce-the-checks). |
| Collector, live NGINX | Each NGINX log preset (unbuffered and buffered) first produces counts of 1 hybrid and 99 classical requests. Of those, 98 classical requests use the same TLS socket. Since 2026-12-14 three more hybrid requests follow, two of them on a resumed session, so a run ends at 4 hybrid and 99 classical requests in 103 records. The buffered count is checked after flushing while NGINX is still running. A plain HTTP request and a handshake-only connection add zero entries in this configuration. | NGINX, OpenSSL, standard-library HTTPS client and an HTTP scrape of the packaged executable. Recorded with collector 0.8.0 and the `pqtls1` log format. Repeated on 2026-12-09 with collector 0.9.0 and both log formats, on NGINX 1.30.8 built with OpenSSL 3.5.10, and on 2026-12-14 with the resumed sessions, on NGINX 1.30.8 built with OpenSSL 3.5.9. |
| Alert rules | An exact 5% classical share stays below the firing condition. Missing-only traffic can trigger the evidence alert. Invalid-record alerts fire and recover. Prior checks cover quiet traffic, scrape failures, stale snapshots and regressions. `PQTLSClientRefused` fires while the latest recent run has a refused observation. | Both Prometheus rule suites, using synthetic time series in `promtool`. |

## Verify endpoint enforcement

The two optional NGINX profiles have a separate loopback integration suite. Across both RSA and ECDSA P-256 certificates, a hybrid-only client and a client initially sending a classical key share but advertising hybrid negotiated X25519MLKEM768. The preferred profile also served the TLS 1.3 classical-only and TLS 1.2 clients on the test listener. The required profile rejected both before any HTTP request reached the handler. See the [policy guide](nginx/README.md) for compatibility and rollout details.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Verify disk and runtime drift

Run `python nginx/test_drift.py --nginx /usr/sbin/nginx` from an environment with the installed wheel and group-aware Python. The test starts with a required endpoint, edits the included policy to prefer hybrid, reloads it, restores the strict file before reloading again, and checks each combination of disk and runtime results. It also checks a preferred baseline, unreadable/invalid evidence, the untrusted-certificate case and the exported per-dimension metrics. [Interpret results](nginx/DRIFT.md)

## Verify mutual TLS against NGINX

NGINX's `ssl_verify_client` completes the TLS handshake and refuses the client at the HTTP level, which the probe cannot see. `nginx/test_mtls.py` runs a real NGINX that way and records what each client sees. It needs a group-aware Python 3.15+ with the toolkit and its `test` extra installed, and an NGINX linked to OpenSSL 3.5+. `nginx/build-test-nginx.sh` builds one into a new or empty absolute prefix: it uses pinned OpenSSL 3.5.9, NGINX 1.30.8 and PCRE2 10.49 sources, checks each against a SHA-256 in the script, needs no sudo and removes its build trees afterwards.

```sh
sh nginx/build-test-nginx.sh <prefix>
python3.15 nginx/test_mtls.py --nginx <prefix>/sbin/nginx
```

Add `--collector collector/target/release/pqtls-collector` to let the collector also read the access log. The script starts NGINX on loopback with `ssl_verify_client on`, the `require-hybrid.conf` policy and the collector's log format. It connects with a valid certificate, none, an expired one and one from an untrusted CA, and checks the negotiated group, the HTTP status, `$ssl_client_verify` and the log line for each. It then runs the probe once for each of the four clients. It prints a JSON report and ends with a `PASS` line, or exits with `FAIL` and the problems. The [measured results](nginx/README.md#require-client-certificates-with-nginx) are in the NGINX guide.

## Verify Slack delivery locally

The [Slack integration smoke test](monitoring/slack/README.md#verify-locally) uses Alertmanager's native Slack receiver and a loopback substitute for the webhook. The test expects four firing and four resolved Slack notifications, plus separate delivery to a pre-existing receiver. An unrelated control alert reaches only the existing receiver.

## Run the suites

Start in the `pytest-pqtls` directory. The commands below install this checkout and run its current suite. To validate the released 0.11.0 wheel instead, follow the [0.11.0 release checks](../verification/0.11.0.md#check-the-wheel-yourself). The following commands assume a POSIX shell and a hybrid-capable Python 3.15+ linked to OpenSSL 3.5+. Installing test dependencies may require network access. The TLS verification tests use loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q -n 2 tests examples
```

Some tests cover options that are new in 0.11.0. `tests/test_handshake.py` covers the probe's `--write-handshake`, `--baseline-handshake` and `--fail-on-drift` options. `tests/test_hybrid_only_offer.py` covers `--offer-hybrid-only`, and part of `tests/test_protocol_ssh.py` covers the key exchange labels. The `tests/test_mtls_*.py` files and `tests/test_client_auth.py` cover client certificates, and `tests/test_mtls_handshake.py` covers client certificates together with the handshake options. The 0.10.1 wheel and earlier wheels do not have these options, so to run the tests, install this source tree: `python -m pip install -e '.[test]'`, then for example `python -m pytest -q tests/test_handshake.py`.

To test an older application interpreter, install this checkout with its test extras in a separate Python 3.12 environment. Run its pytest with `--pqtls-python=/absolute/path/to/the/3.15/python`. The client still uses Python 3.12 and its own TLS stack. Its positive hybrid cases require a hybrid-capable TLS library. On Python 3.10 the `ssl` module cannot hold a client to X25519, which is the only classical group the fixture's server accepts. Three tests that need such a client are skipped there with that reason, and the classical control of the upload demo stops with `unknown group` before it connects. Python 3.12 accepts the call.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
cargo build --release --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py collector/target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

The smoke harness requires a loopback-capable host, the OpenSSL CLI, and an NGINX HTTP SSL build supporting the hybrid group. Omit `--nginx` to run the file-following scenarios. These collector commands build collector 0.9.0 from this source tree. The archived 0.9.1 release shipped collector 0.8.0. A prebuilt `bin/linux-x86_64/pqtls-collector`, where a copy of the toolkit has one, is that version, and it fails the fresh and resumed scenario of this harness.

## Runtimes without hybrid TLS support

Tests that start the loopback TLS helper need a helper Python that can set and report key-exchange groups. The helper is the `--pqtls-python` interpreter, otherwise `PQTLS_PYTHON`, otherwise the Python running pytest. If it cannot, those tests are skipped with a reason that names the interpreter, and the rest of the suite still runs. Set `PQTLS_REQUIRE_HYBRID=1` to run them anyway, so an unsupported runtime fails instead of skipping. The CI workflow and release checks set it.

uv's managed CPython 3.15 builds include OpenSSL 3.5. On Linux x86-64, from this directory:

```sh
uv python install 3.15
uv venv --python 3.15 .venv
VIRTUAL_ENV=.venv uv pip install -e '.[test]'
PQTLS_REQUIRE_HYBRID=1 .venv/bin/python -m pytest -q -n 2 tests examples
```

**Current measurements.** The rows marked 0.11.0 were measured on 2026-12-16 on the source that version 0.11.0 is built from, which has 1,935 tests. GitHub Actions ran that source on 2026-12-17 and every check passed: Python 3.11 to 3.14 gave 1,562 passed and 373 skipped each, Python 3.10 1,561 passed and 373 skipped, Python 3.10 with a Python 3.15 helper 1,616 passed and 318 skipped, and Python 3.15 with `PQTLS_REQUIRE_HYBRID=1` 1,927 passed and 8 skipped. In the same run the collector job passed its 12 unit tests and the file-following scenarios, the NGINX job passed the mutual TLS check, the policies, the drift checker and the collector's live scenario, and the alert rule job passed both rule suites. The row marked "before the fixes of 2026-12-14" was measured that day on the tree before its fixes, which had 1,490 tests. GitHub Actions ran it on 2026-12-14 and every check passed: Python 3.10 to 3.14 gave 1,194 passed and 296 skipped each, Python 3.10 with a Python 3.15 helper 1,242 passed and 248 skipped, Python 3.15 with `PQTLS_REQUIRE_HYBRID=1` 1,482 passed and 8 skipped, and the collector job 12 unit tests. On 2026-12-15 it ran the tree of that day, which had 1,650 tests, and every check passed: Python 3.10 to 3.14 gave 1,277 passed and 373 skipped each, Python 3.10 with a Python 3.15 helper 1,332 passed and 318 skipped, and Python 3.15 with `PQTLS_REQUIRE_HYBRID=1` 1,642 passed and 8 skipped. The other jobs of that run passed the same checks as on 2026-12-17. The rows marked 0.10.1 were measured on 2026-12-10 on the source that version 0.10.1 is built from, which had 743 tests, and were not repeated. The CI workflow on GitHub Actions reproduced the first three of those with the same counts, and its Python 3.11 to 3.14 jobs gave the fourth. The packaged wheel has its own [release checks](../verification/0.11.0.md).

**Two sets of tools.** The figures for 0.11.0 come from two sets of tools. Each was installed for its runs, in WSL2. The runs of 2026-12-09 used Python 3.15.3, OpenSSL 3.5.10, NGINX 1.30.8 built with that OpenSSL, and promtool 3.16.0. The runs of 2026-12-14 to 2026-12-16 used CPython 3.15.1 and 3.12.15 from uv, OpenSSL 3.5.9, NGINX 1.30.8 built with that OpenSSL, and promtool 2.53.3. Every figure in these guides carries its date, and the date says which set it came from.

| Source | Runtime | `PQTLS_REQUIRE_HYBRID` | Result |
|---|---|---|---|
| 0.11.0 | Linux x86-64, uv CPython 3.15.1, OpenSSL 3.5.9 | `1` | 1,927 passed, 8 skipped (opt-in vectors and release-only checks) |
| 0.11.0 | Linux x86-64, uv CPython 3.12.15, OpenSSL 3.5.9 | unset | 1,562 passed, 373 skipped |
| 0.11.0 | Linux x86-64, uv CPython 3.12.15 with a CPython 3.15.1 helper (`--pqtls-python`) | unset | 1,620 passed, 315 skipped |
| 0.11.0 | Windows 11, uv CPython 3.15.0rc3, OpenSSL 3.5.9 | `1` | 1,697 passed, 234 skipped, 4 failed |
| Before the fixes of 2026-12-14 | Linux x86-64, Ubuntu CPython 3.12.3, OpenSSL 3.0.13, with a CPython 3.15.1 helper | unset | 1,217 passed, 245 skipped, 28 failed and 3 errors. A client on OpenSSL 3.0 cannot offer the hybrid group, so the fixtures observed X25519 |
| 0.10.1 | Linux x86-64, uv CPython 3.15.1, OpenSSL 3.5.9 | `1` | 735 passed, 8 skipped (opt-in vectors and release-only checks) |
| 0.10.1 | Linux x86-64, uv CPython 3.10.22, OpenSSL 3.5.9 | unset | 642 passed, 101 skipped |
| 0.10.1 | Linux x86-64, uv CPython 3.10.22 with a CPython 3.15.1 helper (`--pqtls-python`) | unset | 676 passed, 67 skipped |
| 0.10.1 | Linux x86-64 on GitHub Actions, uv CPython 3.11.17, 3.12.15, 3.13.17 and 3.14.9, OpenSSL 3.5.9 | unset | 642 passed, 101 skipped on each |
| 0.10.1 | Linux x86-64, Ubuntu CPython 3.12.3, OpenSSL 3.0.13 | `1` | 24 failed and 19 errors, as intended for an unsupported runtime |
| 0.10.1 | Windows 11, CPython 3.12 | unset | 553 passed, 187 skipped, 3 failed |

The Windows failures come from the tests' platform assumptions. The first three below fail on both Windows rows. The fourth needs group inspection, so CPython 3.12 skips it. The fifth needs it too, and it fails only now and then. Most of the 234 skips on Windows are tests that need POSIX features: descriptor-relative opens, a POSIX shell, named pipes, process groups. Release verification on Windows covers offline scans only; see [Limitations](../LIMITATIONS.md).

- `tests/test_execution.py::test_stream_delivers_before_eof` waits on a pipe with `select`, which Windows supports only for sockets (WinError 10038).
- `tests/test_drift.py::test_multiline_dump_path_preserves_include_through_directory_alias` creates a file name containing a colon and a newline, which Windows rejects.
- `tests/test_drift.py::test_create_only_preserves_destination_entry[dangling-symlink]` compares a symlink target, and Windows returns it with a `\\?\` prefix.
- `tests/test_probe.py::test_local_failure_emits_inconclusive_snapshot[refused-connection_error]` gives the probe 0.5 s to see a refused connection. Windows took 2.03 s to refuse a connection to a loopback port that does not listen, so the probe reports `timeout`.
- `tests/test_fixture_mtls.py::test_every_handshake_made_to_read_one_refusal_is_counted[lost-twice-then-read]` counts the handshakes that a client needs to read one refusal. On a busy Windows computer a connection reset can discard the alert, and the client then needs one more. On Linux it passed 600 of 600 runs under load.

Give a run on Windows its own `--basetemp`, as the Windows row for 0.11.0 had. Both rows of `tests/test_execution.py::test_event_triggered_fixture_reports_suite_outcome` start an inner pytest and pass it the interpreter's path as a separate argument. Pytest then takes a folder above both the test and the interpreter as its root, and lists every folder on the way down. With the test files in a very full system temp folder, each row took 34 to 60 s instead of 2.2 s, and in one full run both failed because the inner pytest ended with exit 2.

## What the suite contains

**Measured on 2026-12-16, on the source that version 0.11.0 is built from.** The Python suite has 1,935 tests in 34 files. They come from 572 test functions, many of which run with several inputs. The test code is 15,667 lines, for 9,988 lines of toolkit source in 36 files. The Rust collector has 12 unit tests of its own, last run on 2026-12-17. The collector's smoke harness and the suites that need NGINX, promtool or Alertmanager are not part of these counts.

| Area | Tests | Test files |
|---|---|---|
| Client certificates (mutual TLS): the loading and the refusal verdict, the probe, the drift check, the fixture, the MCP server, the scan check and the upload demo | 498 | `test_client_auth.py`, `test_mtls_probe.py`, `test_mtls_drift.py`, `test_fixture_mtls.py`, `test_mtls_mcp.py`, `test_mtls_scan_check.py`, `test_mtls_handshake.py`, `examples/test_upload_mtls.py` |
| Handshake comparison and the hybrid-only offer | 294 | `test_handshake.py`, `test_hybrid_only_offer.py` |
| Source discovery and inventories: HTTP routes and clients, source and infrastructure cryptography, packet captures | 406 | `test_discovery.py`, `test_discovery_destinations.py`, `test_discovery_hardening.py`, `test_crypto_inventory.py`, `test_infra_inventory.py`, `test_pcap.py` |
| Protocol checks: SSH, SMTP, IMAP, POP3 and PostgreSQL | 124 | `test_protocol_ssh.py`, `test_protocol_mail.py`, `test_protocol_postgres.py` |
| SARIF, CycloneDX CBOM, MCP tools and the pull-request gate | 123 | `test_sarif.py`, `test_cbom.py`, `test_mcp.py`, `test_pr_gate.py` |
| TLS measurements: fixture, endpoint probe, drift and the upload demo | 113 | `test_fixture.py`, `test_probe.py`, `test_drift.py`, `examples/test_upload.py` |
| Runner, retries and job queue | 133 | `test_execution.py` |
| Reports that cannot be written, and unexpected errors | 94 | `test_output_failure.py` |
| Reports, metrics and terminal output | 99 | `test_reporting.py`, `test_telemetry.py`, `test_terminal.py` |
| Release and packaging checks | 28 | `test_release.py` |
| ACVP known-answer controls | 23 | `test_conformance.py` |
| **Total** | **1,935** | 34 files |

### Code coverage

**Measured on 2026-12-10 on the source that version 0.10.1 is built from, on Linux x86-64 with uv CPython 3.15.1, OpenSSL 3.5.9 and `PQTLS_REQUIRE_HYBRID=1`.** It has not been measured again for 0.11.0, so the figures leave out the code for client certificates, the handshake comparison and the hybrid-only offer. The suite executed 87.9% of the toolkit's statements (5,287 of 6,018) and 81.2% of its branches (2,128 of 2,620). The measurement used coverage.py 7.18.0 with branch tracking, and it counted the subprocesses the tests start, such as the command-line tools and the TLS helper. The result was 735 passed and 8 skipped, the same as without measurement.

| Part of `src/pytest_pqtls` | Statements | Lines executed | Branches executed |
|---|---|---|---|
| `discovery/`: scanners, inventories, exports, packet captures and MCP tools | 3,396 | 91.8% | 84.9% |
| Fixture, probe, drift, runner, reports, protocol checks and known-answer controls | 2,622 | 82.7% | 74.4% |
| **All 34 files** | **6,018** | **87.9%** | **81.2%** |

The least covered file is `conformance.py`, at 52.5% of lines: six of its tests need vectors and a reference build that you supply, and a standard run skips them. Coverage counts the code that ran, not the behavior that was checked; the [cases above](#cases-you-can-reproduce) say what the tests assert. coverage.py is not a project dependency, and the CI workflow does not measure coverage.

To repeat the measurement, use the `.venv` environment created [above](#runtimes-without-hybrid-tls-support), from this directory:

```sh
VIRTUAL_ENV=.venv uv pip install coverage
work=$(mktemp -d)
cat > "$work/coveragerc" <<EOF
[run]
branch = True
source_pkgs = pytest_pqtls
parallel = True
patch = subprocess
sigterm = True
data_file = $work/.coverage
EOF
PQTLS_REQUIRE_HYBRID=1 .venv/bin/python -m coverage run --rcfile="$work/coveragerc" -m pytest -q -p no:cacheprovider -p no:xdist tests examples
.venv/bin/python -m coverage combine --rcfile="$work/coveragerc"
.venv/bin/python -m coverage json --rcfile="$work/coveragerc" -o "$work/coverage.json"
```

The `totals` object in `coverage.json` holds `num_statements`, `covered_lines`, `num_branches` and `covered_branches`. `coverage report` prints one combined figure instead, 85.8% for this run.

## Continuous integration

[`.github/workflows/tests.yml`](../.github/workflows/tests.yml) runs on every pull request and push to `main`. It runs this suite on uv-managed Python 3.15 with `PQTLS_REQUIRE_HYBRID=1`, on Python 3.10 to 3.14 without it, once more on Python 3.10 with a Python 3.15 helper, and the collector's `cargo test`, release build and `collector/tests/smoke.py` without NGINX. A separate job, `NGINX mutual TLS (OpenSSL 3.5)`, builds the test NGINX with `nginx/build-test-nginx.sh` (cached on the content of that script), builds the collector and runs `nginx/test_mtls.py` with both, then `nginx/test_policies.py`, `nginx/test_drift.py` and `collector/tests/smoke.py --nginx`, with the OpenSSL command from that build first on `PATH`. A third job, `Alert rules (promtool)`, downloads promtool 2.53.3, checks the download against a pinned SHA-256 and runs both `promtool test rules` suites and `promtool check rules`. The steps for the policies, the drift checker, both collector scenarios and the alert rules were added on 2026-12-14, after that day's run. They passed on GitHub Actions on 2026-12-17; the current measurements in this guide give that run's counts. The workflow does not run the Alertmanager or dashboard checks, and nothing on Windows or macOS. CodeQL, enabled in the repository's code scanning settings, also scans the Python, Rust and workflow code on each pull request.

## Verification scope

The Python suite also covers retry budgets, evidence retention, stream and batch output, transactional queue admission, event identity, restart recovery and job deadlines. The collector executable suite exercises its configurable source retry limit. See the [execution guide](execution/README.md).

The 0.9.1 release runs used x86-64 Linux, Python 3.15.2 and Python 3.12.16 with a separate 3.15.2 helper, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1, and promtool 2.53.3. The suites validate behavior on those configurations. Production throughput, logging overhead, HTTP/2 or HTTP/3 traffic, and other TLS terminators require separate measurements.
