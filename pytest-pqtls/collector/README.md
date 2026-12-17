# pqtls-collector 0.9.0

A standalone Rust executable for observing the key-exchange groups that NGINX logs for HTTPS requests. It tails a dedicated local file and serves Prometheus metrics over HTTP. The Python fixture and the deployment probe can be installed independently. The collector is versioned on its own. PQ-TLS 0.11.0 comes with collector 0.9.0, which also counts fresh and resumed sessions apart. It is source only: no release has a prebuilt 0.9.0 binary. PQ-TLS 0.10.1 came with collector 0.8.0.

## Run on a Linux host

Build the collector from source with Rust 1.70+. The crate has no third-party dependencies. Run this and the commands below from the toolkit directory, `pytest-pqtls/`:

```sh
cargo build --release --locked --manifest-path collector/Cargo.toml
```

The executable is `collector/target/release/pqtls-collector`. Its tests and the live check ran on x86-64 Linux; build on the host that will run it.

1. Copy `collector/examples/nginx-http.conf` and the adjacent `log-modes/` directory into `/etc/nginx/pqtls/` (or your chosen config directory). In the NGINX `http` block, add:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   In each HTTPS server you want to measure, add **one** mode include alongside its normal access logs. The default setup uses:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   To opt in, replace `unbuffered.conf` with `buffered.conf` on that line. Use the same mode for every server writing to the same TLS log path. An existing installation can also enable buffering by adding `buffer=4k flush=1s` to its dedicated TLS `access_log` directive. Keep one directive for that log.

   | Mode | When the collector can read each record |
   | --- | --- |
   | Unbuffered (default) | As soon as NGINX writes the request record and the collector next reads the file. |
   | Buffered (opt-in) | After NGINX flushes its 4 KiB buffer. Under light traffic this adds about one second before the next collector poll. Under heavier traffic the buffer can fill sooner. An abrupt worker exit can lose pending records. |

   To switch back, select `unbuffered.conf` (or remove the two buffering parameters), then validate and reload as in step 2. Both modes use the same path, collector command and Prometheus counters.

   If the server inherits access logs from its parent, repeat the inherited directives in the server or add the collector log alongside them at the parent level. Check for location-level access-log overrides. Keep the NGINX writer and collector reader pointed at the same file. Containers should mount the log directory, so the reader can see replacement files after rotation.

2. Run `nginx -t` and reload NGINX through your usual deployment process. NGINX 1.21.5+ with OpenSSL 3.0+ supports the negotiated group variable. Actual hybrid negotiation also needs a group supported by the client and the terminator. The included live test last ran on 2026-12-14 with collector 0.9.0, on NGINX 1.30.8 built with OpenSSL 3.5.9. The release run used collector 0.8.0, NGINX 1.26.3 and OpenSSL 3.5.9. This default log format is read by collector 0.8.0 and 0.9.0 alike. To count fresh and resumed sessions apart, read [Fresh and resumed sessions](#fresh-and-resumed-sessions) first: that format needs collector 0.9.0.

3. Start the collector as a user with read access to that log.

   ```sh
   ./collector/target/release/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. Send an HTTPS request and inspect the result from a second terminal.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` means the file was accessible on the last poll. A valid sample looks like `pqtls_live_requests_total{class="hybrid"} 1`. Connect Prometheus using `examples/prometheus.yml` in the collector directory. The default listener accepts local scrapes. For remote scraping, use `--listen PRIVATE_IP:9469` on a trusted monitoring network. The endpoint serves plain HTTP without authentication.

## What gets counted

Each completed access-log entry increases one request counter. Connection reuse and HTTP/2 multiplexing can produce many entries for one handshake. Failed handshakes and TLS traffic that never generates an access-log entry are outside this metric. Scope the dedicated log to the TLS terminator serving the clients of interest. If a CDN terminates public TLS, an origin-side collector observes the origin leg. On mutual TLS traffic the collector cannot tell an accepted client from a refused one. With `ssl_verify_client`, NGINX wrote the same `pqtls1|$ssl_protocol|$ssl_curve` line for a valid certificate, no certificate, an expired one and one from an untrusted CA, so each counts under the negotiated group. This was established from the log lines the real NGINX wrote and from the collector's source; the [measured table](../nginx/README.md#require-client-certificates-with-nginx) has the details.

| Metric or class | Meaning |
| --- | --- |
| `hybrid` | Allowlisted X25519MLKEM768, SecP256r1MLKEM768 or SecP384r1MLKEM1024, by name or assigned TLS hex ID. |
| `classical` | Allowlisted X25519, X448, NIST P-256/P-384/P-521 or FFDHE groups, including common aliases and their TLS hex IDs. |
| `missing` | The log includes an empty group or the NGINX missing-value marker. |
| `unknown` | The group field has a value outside those lists. This includes other hybrid, experimental and standalone PQ groups until mappings are added. |
| `pqtls_live_session_requests_total` | The requests whose log record carries the reuse flag, split by `session`: `fresh` or `resumed`. See [Fresh and resumed sessions](#fresh-and-resumed-sessions). |
| `pqtls_live_invalid_records_total` | Complete lines with an unexpected schema, invalid encoding or a length above 512 bytes. |
| `pqtls_live_log_source_up` | File-follow health at the last poll. Zero during a missing or unreadable source. |

The dedicated format is `pqtls1|$ssl_protocol|$ssl_curve`. A second format adds one field for session reuse: see [Fresh and resumed sessions](#fresh-and-resumed-sessions). Neither includes client addresses, URLs, request bodies or user-supplied labels. NGINX can log the negotiated group by name or in hexadecimal. The plural `$ssl_curves` variable describes groups offered by the client. [NGINX SSL variables](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

### Fresh and resumed sessions

A client that connected recently can resume its TLS session and skip the full handshake. The default log format does not record this. To record it, include `collector/examples/nginx-http-sessions.conf` in place of `nginx-http.conf`, never beside it: both files define the same format name. Its format is `pqtls2|$ssl_protocol|$ssl_curve|$ssl_session_reused`. In the last field NGINX writes `.` when the connection did a full handshake and `r` when it resumed a session. Collector 0.9.0 or later counts the two apart:

```text
pqtls_live_session_requests_total{class="hybrid",session="fresh"} 12
pqtls_live_session_requests_total{class="hybrid",session="resumed"} 3
```

- **`fresh`:** the connection did a full handshake, so the logged group was negotiated on that connection.
- **`resumed`:** the logged group is not confirmed for that connection. TLS 1.3 can resume with a new key exchange, or from the saved secret alone (PSK-only). In the PSK-only case the logged group can come from the earlier handshake. The log does not show which case applied.
- **`fresh` can undercount new key exchanges,** because a resumed session may have run one too. It is the count where the group is known to belong to the connection.
- **These are still request counts.** Every request on a connection is counted under that connection's session, so a keep-alive connection can add many `fresh` requests for one handshake.
- **`pqtls_live_requests_total` has not changed.** It counts every valid record, fresh and resumed together. The shipped dashboard and sample alert rules read it, so they still mix the two. Nothing shipped reads the session series yet.
- **Any other value in the last field is an invalid record.** The collector does not guess.
- **With the default format there is no split.** Those records carry no flag. They are counted in `pqtls_live_requests_total` only, and the session series stay at zero.

The four classes mean the same as in the table above. [NGINX `$ssl_session_reused`](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_session_reused)

### Upgrading from collector 0.8.0

Toolkit 0.10.1 came with collector 0.8.0. A prebuilt `bin/linux-x86_64/pqtls-collector`, where your copy of the toolkit has one, is that collector. It reads the default format, so it keeps working with `nginx-http.conf`. It counts every `pqtls2` record as invalid, so to switch to `nginx-http-sessions.conf` the order matters:

1. Replace the collector with 0.9.0 or later. `pqtls-collector --version` shows which one is running.
2. Then change the include in the `http` block to `nginx-http-sessions.conf` and reload NGINX.

Collector 0.9.0 reads both formats, so step 1 is safe on its own. While both formats are in one log, the difference between `pqtls_live_requests_total` and the sum of the session series is the number of requests logged in the default format.

## Alerts and operating limits

The [optional Slack integration](../monitoring/slack/README.md) routes live traffic and collector health alerts through Alertmanager.

The sample policy alerts when classical traffic exceeds 5% of classified requests for five minutes, with at least 100 classified requests per rolling ten minutes. A separate rule tracks gaps in group evidence. Treat thresholds as deployment settings. A fully idle endpoint with readable logs produces no group-share alert. Use the toolkit's active deployment probe when you need an independent signal during idle periods.

The collector polls an idle file every 100 ms and exposes a fixed set of series. Adding the NGINX log entails one additional formatted record per logged request and associated I/O. Throughput and the impact on your proxy need a workload-specific benchmark.

On WSL2, keep collector logs that use rename-and-create rotation on a Linux filesystem. During the rotation check, the Windows-backed mount reported the replacement file size on the open descriptor for the old file. The same collector passed the rotation check on a Linux-native filesystem.

For rename-and-create rotation, configure NGINX to reopen the new file. The collector drains the old file and watches one previous inode for late writes until five idle seconds elapse or the next rotation occurs. Prefer this rotation style. A truncate-and-regrow that happens entirely between polls can skip bytes with copytruncate. The default startup position is the end of an existing log. Counters live in memory and reset on process restart. Entries written during downtime can be missed. For a deliberate replay run use `--from-start`, which reads the current file from byte zero. Keep replay metrics separate from live scrapes.

## Build and reproduce the checks

From the `collector` directory, the Rust build and unit tests need no third-party crates.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

The run without `--nginx` follows real temporary files. It includes records with each reuse flag, a record in the earlier format and records with an invalid flag.

The NGINX test exercises both shipped log modes with each of the two formats, four runs with the same collector binary. Each run first receives one hybrid HTTPS request and 99 classical HTTPS requests, including 98 on a single keep-alive connection. Every one of them uses a full handshake. Then one OpenSSL client saves its hybrid session and offers it twice, and the test fails unless that client reports both sessions as reused. With `nginx-http-sessions.conf` the test expects 101 requests under `session="fresh"` and 2 under `session="resumed"`. With the default `nginx-http.conf` it expects the session series to stay at zero. Both expect 103 records in the request total. The test also sends plain HTTP and opens a TLS connection without sending HTTP. It waits for the full count while NGINX is running, so the buffered preset exercises the timed flush. Both NGINX and the OpenSSL CLI must support X25519MLKEM768 for this test.

**Measurements with collector 0.9.0 built from source.** The rows dated 2026-12-09 ran in WSL2 with Ubuntu 24.04 and Rust 1.100.1. The rows dated 2026-12-14 ran with the same Rust version and with the tools of that day: NGINX 1.30.8 built with OpenSSL 3.5.9, and promtool 2.53.3. The output of these runs is not in the repository.

| Check | Date | Result |
| --- | --- | --- |
| `cargo test --manifest-path collector/Cargo.toml --locked --offline` | 2026-12-09 | 12 passed |
| `tests/smoke.py` without `--nginx`, Python 3.12.3 | 2026-12-09 | Five scenarios passed |
| `tests/smoke.py --nginx`, NGINX 1.30.8 built with OpenSSL 3.5.10, OpenSSL CLI 3.5.10 | 2026-12-09 | Four live runs passed: each example config, unbuffered and buffered. Each counted 100 TLS requests, 1 hybrid and 99 classical, from exactly 100 records. |
| `tests/smoke.py --nginx`, NGINX 1.30.8 built with OpenSSL 3.5.9, OpenSSL CLI 3.5.9, Python 3.15.1 | 2026-12-14 | Four live runs passed, twice: each example config, unbuffered and buffered. Each counted 103 TLS requests from exactly 103 records: 4 hybrid, 2 of them on a resumed session, and 99 classical. With session tickets turned off in the test's NGINX, the test failed at the client that should have resumed. One earlier attempt stopped in its fourth run with a certificate "not yet valid": the clock of that WSL2 machine steps, and the test makes a new certificate for every run. |
| One request on a full handshake and one on a resumed session, for X25519 and for X25519MLKEM768, sent by a one-off script to the NGINX of 2026-12-09 (built with OpenSSL 3.5.10) with `nginx-http-sessions.conf`, on TLS 1.3 with the unbuffered log mode | 2026-12-09 | NGINX wrote `.` for each full handshake and `r` for each resumed session. The collector counted one request under `session="fresh"` and one under `session="resumed"` for each class, and no invalid record. |
| `promtool test rules`, both suites, promtool 3.16.0 | 2026-12-09 | Both passed |
| `cargo test --manifest-path collector/Cargo.toml --locked --offline`, Rust 1.100.1 | 2026-12-14 | 12 passed |
| `cargo clippy --manifest-path collector/Cargo.toml --locked --offline --all-targets` and `cargo fmt --check`, Rust 1.100.1 | 2026-12-14 | No warnings, and nothing to reformat |
| `tests/smoke.py` without `--nginx`, Python 3.15.1 | 2026-12-14 | Five scenarios passed |
| `promtool test rules`, both suites, and `promtool check rules`, promtool 2.53.3 | 2026-12-14 | Both suites passed. 9 and 7 rules found. |
| `cargo clippy -- -W clippy::incompatible_msrv -D warnings`, Rust 1.99.1 | 2026-12-07 | No warnings: the source uses no standard-library item newer than the declared Rust 1.70. A build with Rust 1.70 itself was not run. Not repeated on 2026-12-09, and its output was not kept. |

The other live NGINX results in this guide and in the [validation guide](../TESTING.md) are release results, recorded with collector 0.8.0 and the earlier log format. The `pqtls2` format has been run against one NGINX version, on loopback and on TLS 1.3. Since 2026-12-14 `tests/smoke.py` sends its own requests on resumed sessions, in both log modes. They offer the hybrid group. A resumed session on a classical group came only from scripts outside the test. Other NGINX versions and TLS libraries have not been checked.

If the endpoint is reachable but all request counts are zero, check the file health gauge, send an HTTPS request after the collector has started, and verify that the relevant NGINX server or location emits the dedicated log. A handshake-only probe produces no request sample in the tested configuration. If the request counts stay at zero while `pqtls_live_invalid_records_total` rises with every request, the collector is older than the log format: NGINX includes `nginx-http-sessions.conf`, and `pqtls-collector --version` must show 0.9.0 or later to read its `pqtls2` records. See the [validation guide](../TESTING.md) for startup, replay and alert cases.

### Configure log source retries

Use `--max-retries 0` for a single attempt or `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` for a bounded recovery window. Omitting the retry count allows continuous recovery. A successful poll resets the consecutive failure count. Use `--poll-ms` to change the idle polling interval. When the retry budget runs out, the metrics listener stays available with source health at zero. After repairing the log source, restart the collector. [Retry and delivery options](../execution/README.md)
