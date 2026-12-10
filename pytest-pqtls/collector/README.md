# pqtls-collector 0.8.0

A standalone Rust executable for observing the key-exchange groups that NGINX logs for HTTPS requests. It tails a dedicated local file and serves Prometheus metrics over HTTP. The Python fixture and the deployment probe can be installed independently. The collector is versioned on its own and has not changed since 0.8.0; PQ-TLS 0.10.0 ships this same collector.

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

2. Run `nginx -t` and reload NGINX through your usual deployment process. NGINX 1.21.5+ with OpenSSL 3.0+ supports the negotiated group variable. Actual hybrid negotiation also needs a group supported by the client and the terminator. The included live test used NGINX 1.26.3 on OpenSSL 3.5.9.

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

Each completed access-log entry increases one request counter. Connection reuse and HTTP/2 multiplexing can produce many entries for one handshake. Failed handshakes and TLS traffic that never generates an access-log entry are outside this metric. Scope the dedicated log to the TLS terminator serving the clients of interest. If a CDN terminates public TLS, an origin-side collector observes the origin leg.

| Metric or class | Meaning |
| --- | --- |
| `hybrid` | Allowlisted X25519MLKEM768, SecP256r1MLKEM768 or SecP384r1MLKEM1024, by name or assigned TLS hex ID. |
| `classical` | Allowlisted X25519, X448, NIST P-256/P-384/P-521 or FFDHE groups, including common aliases and their TLS hex IDs. |
| `missing` | The log includes an empty group or the NGINX missing-value marker. |
| `unknown` | The group field has a value outside those lists. This includes other hybrid, experimental and standalone PQ groups until mappings are added. |
| `pqtls_live_invalid_records_total` | Complete lines with an unexpected schema, invalid encoding or a length above 512 bytes. |
| `pqtls_live_log_source_up` | File-follow health at the last poll. Zero during a missing or unreadable source. |

The dedicated format is `pqtls1|$ssl_protocol|$ssl_curve`. It includes no client addresses, URLs, request bodies or user-supplied labels. NGINX can log the negotiated group by name or in hexadecimal. The plural `$ssl_curves` variable describes groups offered by the client. [NGINX SSL variables](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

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

The NGINX test exercises both shipped log modes with the same collector binary. Each mode receives one hybrid HTTPS request and 99 classical HTTPS requests, including 98 on a single keep-alive connection. The test also sends plain HTTP and opens a TLS connection without sending HTTP. It waits for the full count while NGINX is running, so the buffered preset exercises the timed flush. Both NGINX and the OpenSSL CLI must support X25519MLKEM768 for this test.

If the endpoint is reachable but all request counts are zero, check the file health gauge, send an HTTPS request after the collector has started, and verify that the relevant NGINX server or location emits the dedicated log. A handshake-only probe produces no request sample in the tested configuration. See the [validation guide](../TESTING.md) for startup, replay and alert cases.

### Configure log source retries

Use `--max-retries 0` for a single attempt or `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` for a bounded recovery window. Omitting the retry count allows continuous recovery. A successful poll resets the consecutive failure count. Use `--poll-ms` to change the idle polling interval. When the retry budget runs out, the metrics listener stays available with source health at zero. After repairing the log source, restart the collector. [Retry and delivery options](../execution/README.md)
