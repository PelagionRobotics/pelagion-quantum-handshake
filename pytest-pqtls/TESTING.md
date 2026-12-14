# TLS toolkit validation guide

Run `python -m pytest -q tests/test_discovery.py` for repository discovery, deployment mapping and real loopback hybrid, classical and untrusted-certificate cases. The tests use small source fixtures for each framework. The [command guide](discovery/README.md) defines inventory coverage and CI exit codes.

## How to read the three measurements

| Tool | Where the observation comes from | A positive result means | An example it cannot establish |
| --- | --- | --- | --- |
| `pq_tls_server` | Server-side group on GET or fixed-length POST requests that complete against a temporary loopback server. | At least one request completed, all its observed groups were X25519MLKEM768, and the fixture recorded no handshake error. | Whether the production CDN uses that group. |
| `pqtls-check` | One certificate- and hostname-verified TLS 1.3 handshake, initiated by the probe. | The endpoint selected X25519MLKEM768 from the probe's offer on that network path. | Whether an application's client makes the same offer or its HTTP request succeeds. |
| `pqtls-collector` | Dedicated access-log records at the NGINX TLS terminator. | Each `hybrid` increment represents one HTTPS request whose recorded group matched the collector's hybrid allowlist. | The number of unique clients or handshakes, or traffic on an unobserved CDN leg. |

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
| Probe, refusal, stalled TLS, missing CA file | Reports `connection_error`, `timeout`, or `local_tls_configuration` respectively. The snapshot contains one inconclusive measurement and zero positive measurements. | Reserved loopback port, silent local listener, or absent local CA file. |
| Probe, invalid arguments | Invalid URL, credentials in URL, invalid port, nonpositive or nonfinite timeout, and invalid metric labels fail before a connection. A pre-existing snapshot is preserved. | CLI parser with a connection sentinel. |
| Probe, DNS, IPv6 URL parsing, and older interpreter | Resolver failure maps to `dns`. A bracketed IPv6 URL passes the expected host and port. Missing group inspection produces `unsupported_runtime`. | Resolver and connection stubs for deterministic tests. Python 3.12 also exercises the actual runtime capability check. IPv6 networking was outside this run. |
| Collector, source lifecycle | Follows new entries by default, replays a file with `--from-start`, resets counters on restart, reads a log created after startup, and drains late writes to the previous log during rotation. | Release executable with real temporary files and HTTP scrapes. |
| Collector, parsing and labels | Splitting a representative byte stream at every possible boundary gives the same totals. A 512-byte record is accepted, a 513-byte record increases the invalid count once, and the next valid line is counted. Unknown values stay in one series. | Rust unit tests, including malformed records and invalid UTF-8. |
| Collector, live NGINX | Each NGINX log preset (unbuffered and buffered) produces counts of 1 hybrid and 99 classical requests. Of those, 98 classical requests use the same TLS socket. The buffered count is checked after flushing while NGINX is still running. A plain HTTP request and a handshake-only connection add zero entries in this configuration. | NGINX, OpenSSL, standard-library HTTPS client and an HTTP scrape of the packaged executable. |
| Alert rules | An exact 5% classical share stays below the firing condition. Missing-only traffic can trigger the evidence alert. Invalid-record alerts fire and recover. Prior checks cover quiet traffic, scrape failures, stale snapshots and regressions. | Both Prometheus rule suites, using synthetic time series in `promtool`. |

## Verify endpoint enforcement

The two optional NGINX profiles have a separate loopback integration suite. Across both RSA and ECDSA P-256 certificates, a hybrid-only client and a client initially sending a classical key share but advertising hybrid negotiated X25519MLKEM768. The preferred profile also served the TLS 1.3 classical-only and TLS 1.2 clients on the test listener. The required profile rejected both before any HTTP request reached the handler. See the [policy guide](nginx/README.md) for compatibility and rollout details.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Verify disk and runtime drift

Run `python nginx/test_drift.py --nginx /usr/sbin/nginx` from an environment with the installed wheel and group-aware Python. The test starts with a required endpoint, edits the included policy to prefer hybrid, reloads it, restores the strict file before reloading again, and checks each combination of disk and runtime results. It also checks a preferred baseline, unreadable/invalid evidence, the untrusted-certificate case and the exported per-dimension metrics. [Interpret results](nginx/DRIFT.md)

## Verify Slack delivery locally

The [Slack integration smoke test](monitoring/slack/README.md#verify-locally) uses Alertmanager's native Slack receiver and a loopback substitute for the webhook. The test expects four firing and four resolved Slack notifications, plus separate delivery to a pre-existing receiver. An unrelated control alert reaches only the existing receiver.

## Run the suites

Start in the `pytest-pqtls` directory. The commands below install this checkout and run its current suite. To validate the released 0.10.1 wheel instead, follow the [0.10.1 release checks](../verification/0.10.1.md#check-the-wheel-yourself). The following commands assume a POSIX shell and a hybrid-capable Python 3.15+ linked to OpenSSL 3.5+. Installing test dependencies may require network access. The TLS verification tests use loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q -n 2 tests examples
```

To test an older application interpreter, install this checkout with its test extras in a separate Python 3.12 environment. Run its pytest with `--pqtls-python=/absolute/path/to/the/3.15/python`. The client still uses Python 3.12 and its own TLS stack. Its positive hybrid cases require a hybrid-capable TLS library.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
cargo build --release --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py collector/target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

The smoke harness requires a loopback-capable host, the OpenSSL CLI, and an NGINX HTTP SSL build supporting the hybrid group. Omit `--nginx` to run the file-following scenarios. For another Unix architecture, build from source with `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` and use `collector/target/release/pqtls-collector` as the executable.

## Runtimes without hybrid TLS support

Tests that start the loopback TLS helper need a helper Python that can set and report key-exchange groups. The helper is the `--pqtls-python` interpreter, otherwise `PQTLS_PYTHON`, otherwise the Python running pytest. If it cannot, those tests are skipped with a reason that names the interpreter, and the rest of the suite still runs. Set `PQTLS_REQUIRE_HYBRID=1` to run them anyway, so an unsupported runtime fails instead of skipping. The CI workflow and release checks set it.

uv's managed CPython 3.15 builds include OpenSSL 3.5. On Linux x86-64, from this directory:

```sh
uv python install 3.15
uv venv --python 3.15 .venv
VIRTUAL_ENV=.venv uv pip install -e '.[test]'
PQTLS_REQUIRE_HYBRID=1 .venv/bin/python -m pytest -q -n 2 tests examples
```

**Current measurements, 2026-12-10, from the repository's source tree.** Version 0.10.1 is built from this source; the packaged wheel has its own [release checks](../verification/0.10.1.md). The tree has 743 tests, 146 more than the 0.10.0 release: they were added with the fixes in 0.10.1. The CI workflow on GitHub Actions reproduced the first three rows with the same counts, and its Python 3.11 to 3.14 jobs gave the fourth row.

| Runtime | `PQTLS_REQUIRE_HYBRID` | Result |
|---|---|---|
| Linux x86-64, uv CPython 3.15.1, OpenSSL 3.5.9 | `1` | 735 passed, 8 skipped (opt-in vectors and release-only checks) |
| Linux x86-64, uv CPython 3.10.22, OpenSSL 3.5.9 | unset | 642 passed, 101 skipped |
| Linux x86-64, uv CPython 3.10.22 with a CPython 3.15.1 helper (`--pqtls-python`) | unset | 676 passed, 67 skipped |
| Linux x86-64 on GitHub Actions, uv CPython 3.11.17, 3.12.15, 3.13.17 and 3.14.9, OpenSSL 3.5.9 | unset | 642 passed, 101 skipped on each |
| Linux x86-64, Ubuntu CPython 3.12.3, OpenSSL 3.0.13 | `1` | 24 failed and 19 errors, as intended for an unsupported runtime |
| Windows 11, CPython 3.12 | unset | 553 passed, 187 skipped, 3 failed |

The three Windows failures come from the tests' platform assumptions. Release verification on Windows covers offline scans only; see [Limitations](../LIMITATIONS.md).

- `tests/test_execution.py::test_stream_delivers_before_eof` waits on a pipe with `select`, which Windows supports only for sockets (WinError 10038).
- `tests/test_drift.py::test_multiline_dump_path_preserves_include_through_directory_alias` creates a file name containing a colon and a newline, which Windows rejects.
- `tests/test_drift.py::test_create_only_preserves_destination_entry[dangling-symlink]` compares a symlink target, and Windows returns it with a `\\?\` prefix.

## What the suite contains

**Current measurement, 2026-12-10, of the repository's source tree.** The Python suite has 743 tests in 23 files. They come from 307 test functions, many of which run with several inputs. The test code is 8,113 lines, for 7,820 lines of toolkit source in 34 files. The Rust collector has 7 unit tests of its own. The collector's smoke harness and the suites that need NGINX, promtool or Alertmanager are not part of these counts.

| Area | Tests | Test files |
|---|---|---|
| Source discovery and inventories: HTTP routes and clients, source and infrastructure cryptography, packet captures | 204 | `test_discovery.py`, `test_discovery_hardening.py`, `test_crypto_inventory.py`, `test_infra_inventory.py`, `test_pcap.py` |
| SARIF, CycloneDX CBOM, MCP tools and the pull-request gate | 123 | `test_sarif.py`, `test_cbom.py`, `test_mcp.py`, `test_pr_gate.py` |
| Protocol checks: SSH, SMTP, IMAP, POP3 and PostgreSQL | 89 | `test_protocol_ssh.py`, `test_protocol_mail.py`, `test_protocol_postgres.py` |
| Reports that cannot be written, and unexpected errors | 87 | `test_output_failure.py` |
| TLS measurements: fixture, endpoint probe, drift and the upload demo | 80 | `test_fixture.py`, `test_probe.py`, `test_drift.py`, `examples/test_upload.py` |
| Runner, retries and job queue | 75 | `test_execution.py` |
| Reports, metrics and terminal output | 38 | `test_reporting.py`, `test_telemetry.py`, `test_terminal.py` |
| Release and packaging checks | 24 | `test_release.py` |
| ACVP known-answer controls | 23 | `test_conformance.py` |
| **Total** | **743** | 23 files |

### Code coverage

**Current measurement, 2026-12-10, on Linux x86-64 with uv CPython 3.15.1, OpenSSL 3.5.9 and `PQTLS_REQUIRE_HYBRID=1`.** The suite executed 87.9% of the toolkit's statements (5,287 of 6,018) and 81.2% of its branches (2,128 of 2,620). The measurement used coverage.py 7.18.0 with branch tracking, and it counted the subprocesses the tests start, such as the command-line tools and the TLS helper. The result was 735 passed and 8 skipped, the same as without measurement.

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

[`.github/workflows/tests.yml`](../.github/workflows/tests.yml) runs on every pull request and push to `main`. It runs this suite on uv-managed Python 3.15 with `PQTLS_REQUIRE_HYBRID=1`, on Python 3.10 to 3.14 without it, once more on Python 3.10 with a Python 3.15 helper, and the collector's `cargo test` and release build. It does not run the NGINX, Prometheus, Alertmanager or dashboard checks above. CodeQL, enabled in the repository's code scanning settings, also scans the Python, Rust and workflow code on each pull request.

## Verification scope

The Python suite also covers retry budgets, evidence retention, stream and batch output, transactional queue admission, event identity, restart recovery and job deadlines. The collector executable suite exercises its configurable source retry limit. See the [execution guide](execution/README.md).

The 0.9.1 release runs used x86-64 Linux, Python 3.15.2 and Python 3.12.16 with a separate 3.15.2 helper, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1, and promtool 2.53.3. The suites validate behavior on those configurations. Production throughput, logging overhead, HTTP/2 or HTTP/3 traffic, and other TLS terminators require separate measurements.
