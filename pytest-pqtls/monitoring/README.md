# Monitor TLS migration

The package runs a one-shot check after a deployment or exports evidence collected by an existing pytest run. The two sources have distinct `check` labels. Each publishes a snapshot for a stable service and environment. Application processes require no monitoring agent or SDK.

## Try it on a deployed HTTPS service

Run from the environment with the installed wheel and Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. Replace the example URL with your service. Supply `--ca-file` for a private trust root.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

The command makes one TLS 1.3 handshake, validates the certificate chain and hostname, and prints JSON with the negotiated group, duration and bounded reason code. It sends no HTTP request. A representative classical result is `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. DNS failure, timeout, invalid certificate, TLS failure and unsuitable local runtime produce separate reason codes and the outcome `inconclusive`. A TLS-1.2-only endpoint also produces an inconclusive TLS 1.3 handshake. The probe offers one hybrid group, X25519MLKEM768, alongside three classical groups. The result describes the selected group on the tested path, including any TLS terminator. For an endpoint that asks for a client certificate, the probe can present one; see [the client certificate section](../README.md#check-an-endpoint-that-asks-for-a-client-certificate).

By default all successfully reported findings return exit code 0. Add `--require-hybrid` to return 1 for a classical result, 2 for an inconclusive one or 3 for a refused one (the server refused the client's certificate after the TLS handshake). Invalid input exits 2. So does a report that cannot be written to stdout; version 0.10.0 exits 1 or 120 in that case. The metrics file is written before the policy exit, so CI can publish a failed check's evidence.

`--metrics-file` must not name the file that `--ca-file`, `--retry-config` or `--baseline-handshake` names, or the file that the environment variable `SSL_CERT_FILE` or `SSLKEYLOGFILE` names, however the path is spelled. Such a run stops with exit 2 before it connects, and the file is left as it was. The 0.10.1 wheel and earlier wheels write the snapshot over that file and exit as they would without the clash: 0 for a hybrid result, and 0 for every result without `--require-hybrid`.

An empty `--metrics-file`, for example from an unset shell variable, stops `pqtls-check` and `pqtls-drift check` with exit 2 before they connect. An empty `--pqtls-metrics-file` stops pytest with its usage error, exit 4, before any test runs. The 0.10.1 wheel and earlier wheels run the check, write no snapshot and say nothing about it.

`SSLKEYLOGFILE` must not name the file that `--ca-file`, `--retry-config`, `--baseline-handshake` or `SSL_CERT_FILE` names either, because OpenSSL would append TLS session secrets to it. Such a run stops the same way. The 0.10.1 wheel and earlier wheels append them.

The `refused` result, exit code 3 and the client certificate options are in the source tree. The 0.10.1 wheel and earlier wheels do not have them, so install the toolkit from this checkout first (`python -m pip install -e .` in `pytest-pqtls/`). With the 0.10.1 wheel a server that demands a client certificate reads `hybrid` or `classical` and exits 0: see [what changes for existing checks](../README.md#what-changes-for-existing-checks).

### Interpret the probe output

| JSON result and reason | Meaning and next check |
| --- | --- |
| `hybrid / negotiated` | This probe negotiated X25519MLKEM768. Read `group` for the value. |
| `classical / negotiated` | The endpoint and probe selected an offered classical group. Inspect the group policy at the terminator reached by this probe. To learn whether the endpoint would accept the hybrid group at all, [offer it alone](#after-a-classical-result-offer-the-hybrid-group-alone). |
| `inconclusive / certificate_verification` | Check the trust chain and the hostname in the URL. |
| `inconclusive / tls_handshake` | Negotiation failed. A TLS-1.2-only endpoint is one reproducible cause. |
| `inconclusive / dns`, `connection_error`, or `timeout` | Check name resolution, reachability, and handshake responsiveness from the probe host. No connection was made, the connection was reset during the handshake, or no handshake was answered in time. |
| `inconclusive / closed_after_handshake` | The handshake completed, and `group` shows what was negotiated. The server had asked for a client certificate, and the connection then ended before the probe had the server's verdict: closed, reset, or ended by an alert that refuses nothing. Run the check again, or let `--retries` do that. If the reason stays, look at what the server does with this client right after the handshake. |
| `refused / client_certificate_required` | The handshake completed, no client certificate was sent, and the server then refused the client with a TLS alert. `group` still shows what was negotiated. Supply `--client-cert` and `--client-key`. |
| `refused / client_certificate_rejected` | A client certificate was sent and the server then refused it after the handshake. Read `alert` for the server's reason, such as `certificate_expired` or `unknown_ca`. |
| `hybrid` or `classical` with `client_certificate` | `presented` means the certificate was sent and the probe saw no refusal at the TLS level. It does not mean the server accepted it. `not_sent` means the server did not ask, or asked but accepts no signature algorithm of the key. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration`, or `unrecognized_group` | Check the probe interpreter, CA file, group support, and the reported group where available. |

A `refused` result is not a refused TCP connection: that stays `inconclusive / connection_error`. The options, the full list of reasons and alerts, and what the probe cannot see (a refusal at the HTTP level, as NGINX makes it) are in the [probe guide](../README.md#check-an-endpoint-that-asks-for-a-client-certificate).

A nonzero exit with `--require-hybrid` can still produce a complete JSON result and snapshot. An invalid command-line argument exits with code 2 before collecting evidence. Only publish a snapshot written by the current invocation. See the [validation guide](../TESTING.md) for reproduction commands and expected results.

### After a classical result: offer the hybrid group alone

A classical result can have two causes that call for different fixes. The endpoint may not support X25519MLKEM768 at all. Or it supports it and still picks a classical group when a client offers both. Add `--offer-hybrid-only` to tell the two apart:

```sh
pqtls-check https://uploads.example.com --offer-hybrid-only
```

This option is in the source tree. The 0.10.1 wheel and earlier wheels do not have it, so install the toolkit from this checkout first (`python -m pip install -e .` in `pytest-pqtls/`). It applies to HTTPS targets only.

When the first handshake comes back classical, the probe makes a second TLS 1.3 handshake to the same host and port. This one offers X25519MLKEM768 and nothing else, with the same certificate checks and the same timeout. What happened is added to the JSON output as `hybrid_only`:

| `hybrid_only.outcome` | Meaning and next check |
| --- | --- |
| `accepted` | The handshake completed, and `group` holds the group it used. Something at this address supports the hybrid group. Look at the order of preference between groups at the terminator, and at whether more than one terminator answers on this address. |
| `rejected` | The endpoint answered with a handshake failure alert. Right after a first handshake that worked, that is how a server says it shares no group with the offer. `reason` is `handshake_failure`. The terminator that answered does not accept the hybrid group, so enable it there. |
| `unknown` | The second handshake got no answer that says either. `reason` is one of the probe's reason codes, such as `timeout`, `connection_error` or `tls_handshake`. Run it again, and check the path from the probe host. |

A classical result with an accepted offer looks like this:

```json
{"result": "classical", "reason": "negotiated", "group": "x25519", "duration_seconds": 0.031, "hybrid_only": {"outcome": "accepted", "group": "X25519MLKEM768"}}
```

What the second handshake does and does not change:

- **The finding stays the first handshake's.** `result`, `group`, `duration_seconds`, the metrics snapshot and the exit code do not change. An endpoint that would accept the hybrid group still negotiated a classical one with this probe, so `--require-hybrid` still exits 1.
- **It runs only after a classical result.** After a hybrid, an inconclusive or a refused result, and without the option, the probe makes one handshake and the output has no `hybrid_only`. A refused result stays without it when the group it reports is a classical one.
- **It presents no client certificate.** TLS 1.3 settles the group before the server looks at the client, so the answer to the second handshake does not depend on one. With `--client-cert` the first handshake presents the certificate and the second does not.
- **It reports what it saw, not why.** `accepted` does not prove a preference order. The two handshakes are two connections, and behind a load balancer they can reach two different terminators.
- **A transient failure follows the retry policy** under its own operation name, `hybrid_only`. An `accepted` or a `rejected` answer is never retried.
- **It adds time before any output.** The probe prints its JSON and writes its metrics after the second handshake. A second handshake that gets no answer adds up to one `--timeout` for each attempt the retry policy allows, plus the waits between attempts. In a managed job, set the `deadline` to cover both handshakes. A job that runs out of time ends as `job_deadline`, and the first handshake's finding is lost with it. To hold the second handshake to one attempt, set `retries` to 0 for the `hybrid_only` operation in the retry policy. `--retries` on the command line overrides that.
- **In a managed job and in the report.** Add the option to the probe job's `args`. `pqtls-run` keeps `hybrid_only` in the job's `evidence`. `pqtls-report` shows the outcome as `hybrid-only offer` in the probe panel when `probe.json` carries it.
- `pqtls-scan-check` does not make the second handshake.

Its tests use a loopback Python and OpenSSL server on Linux (WSL2 Ubuntu). Outside loopback it was run once, on 2026-12-08 from one network path, against six public HTTPS sites. Five negotiated X25519MLKEM768, so the probe made no second handshake. One negotiated X25519 and rejected the hybrid-only offer. An `accepted` answer has been seen on the loopback server only, and no endpoint behind a load balancer with mixed terminators has been tried.

### Compare two runs

The group can stay hybrid while the TLS terminator behind an address changes, for example after a load balancer or CDN configuration change. To notice that, write down what one run saw and compare a later run with it.

These options are in the source tree. The 0.10.1 wheel and earlier wheels do not have them, so install the toolkit from this checkout first (`python -m pip install -e .` in `pytest-pqtls/`). They apply to HTTPS targets only.

```sh
pqtls-check https://uploads.example.com --write-handshake uploads.handshake.json
pqtls-check https://uploads.example.com --baseline-handshake uploads.handshake.json
```

The first command writes the file and adds `"handshake_written": true` to its JSON output. The file holds two sides of one handshake, as seen by the probe:

| Side | Recorded values |
| --- | --- |
| Server | The negotiated group and cipher suite. Whether the server asked the probe to retry with another key share. The order of the extensions in its ServerHello and in its EncryptedExtensions. |
| Probe | The Python and OpenSSL versions and the offered groups. The order of the extensions in its first ClientHello. `hello_digest`, a SHA-256 of that ClientHello without the parts that are new on every connection: the random, the session id and the key share values. |

The file also names the target as host and port, and the UTC time of the run. It holds no certificate and no key material. The probe accepts TLS 1.3 only, so the TLS version is not recorded.

The second command reads the file and adds `handshake_drift` to its JSON output:

| `handshake_drift.status` | Meaning and next check |
| --- | --- |
| `none` | Both runs read every compared value, and all of them are the same. The probe saw the same handshake twice. A change that does not show in these values, or at a terminator this run did not reach, is not ruled out. |
| `incomplete` | One of the runs could not read some values, so the comparison cannot finish. `not_compared` lists them. When the probe's own ClientHello is among them, a server field that differs is listed under `unattributed` and not blamed on the server, because the probe's offer may have changed. |
| `server_changed` | What the probe sent was read in both runs and is the same, and the server side differs. `changed` lists each field with its earlier and current value. Look for a change at the load balancer, CDN or TLS terminator this probe reaches. The result does not say which of them changed. |
| `client_changed` | The probe sent something else, so a different server reply cannot be blamed on the server. The status is decided by what the probe sends: its offered groups, the order of its ClientHello extensions and `hello_digest`. `changed` lists the probe fields that differ. `unattributed` lists the server fields that also differ. With `--fail-on-drift` that run exits 2. Write a new file with the current probe; a rolling comparison does that by itself. |
| `not_comparable` | `reason` says why: `no_handshake` (this run completed none), `target_mismatch`, `baseline_missing`, `baseline_unreadable` (the path cannot be opened, or is not a regular file) or `baseline_invalid` (not a record this version wrote, or larger than 64 KiB). |

**A Python or OpenSSL update is not a changed client.** The record holds the probe's Python and OpenSSL versions, and the comparison shows them without judging by them. When one of them differs from the record, `client_runtime` names it with its earlier and current value, and the status is what the handshake itself shows: `none` when the probe still sends the same ClientHello and the server answers as before, `server_changed` when the server answers differently. Only an update that changes the ClientHello reads as `client_changed`. Measured on 2026-12-15 on one machine: a record written with CPython 3.15.1 compared as `none` under CPython 3.15.0rc2, with exit 0 under `--fail-on-drift` and both Python versions under `client_runtime`. A checkout from before 2026-12-15 reads that run as `client_changed` and exits 2. In a rolling comparison it also replaced the record, so a server change in the same interval was listed once under `unattributed` and never reported as `server_changed`.

A server that still agrees on X25519MLKEM768 but now prefers a classical group reports like this, with `result` still `hybrid`. This is the value of `handshake_drift`:

```json
{"status": "server_changed", "changed": [{"field": "server.encrypted_extensions", "before": [], "after": [10]}], "unattributed": [], "not_compared": [], "client_runtime": [], "baseline_recorded_at": "2026-12-06T09:00:00Z"}
```

Extension numbers are the IANA TLS ExtensionType values. Here 10 is `supported_groups`.

**Compare each run with the one before it.** Pass both options with the same file. The earlier record is read first and replaced at the end of the run, so a change is reported once. Keep the file between runs. On an ephemeral CI runner that means a cache or an artifact of the previous job. The first run has nothing to compare with: it reports `baseline_missing` and writes the file. Every later run that completes a handshake replaces the file, whatever its comparison said. Keep each run's JSON output, because the earlier record is gone once a run has printed its finding. A run that completes no handshake leaves the file as it was and prints `"handshake_written": false`.

A run that could not read every value also replaces the file, even when the earlier record was complete. The values it could not read are then not compared in the next run either. This is how the source tree behaves today, and it may change.

The run prints its finding first and replaces the record after that. `"handshake_written": true` means the new record was written and the run went on to put it in place. If a run that has a record to write cannot print its finding, for example because the reader of the output is gone, the earlier record stays, stderr carries `report_write_failed` and the exit code is 2. The next run then reports the change again. A run that has no record to write and cannot print ends the same way. In both cases a requested metrics snapshot is still written, because the measurement itself is complete. If the last step, putting the record in place, fails after the finding was printed, stderr carries `handshake_write_failed` and the exit code is 2, although the printed finding says `true`. A run that is stopped between the two steps has printed `true` and leaves the earlier record in place, with a file named `.pqtls-handshake.<random>.pending` beside it. That file can be deleted.

**A rolling comparison is not a gate that can be started again.** With `--fail-on-drift`, the run that exits 4 has also replaced the record. The same command started again compares the new handshake with itself, reports `none` and exits 0. So a red job turns green when someone starts it again, although the server is still changed. For a gate, compare with one approved record, as in the next paragraph. The same holds after an interruption: the interrupted run may already have replaced the file. `pqtls-run` therefore does not start an interrupted job with `--write-handshake` again. It ends the job with `reason: interrupted_handshake_write`.

**Compare with one approved record.** Pass only `--baseline-handshake`. The file is never written.

**With a client certificate.** The record holds nothing of the certificate or the key: it ends with EncryptedExtensions, and the certificate comes after that. A run with a certificate and a run without one therefore compare as `none` against the same server. A `refused` run has completed a handshake before the refusal, so it writes and compares a record like any other run. A connection that ends before the server's verdict is `inconclusive / closed_after_handshake`. Its report carries the group, and it writes no record. `--write-handshake` refuses a path that is the certificate or the key file, before it connects.

**Exit codes.** Without `--fail-on-drift` the comparison never changes the exit code. With it, `none` exits 0, `server_changed` exits 4, and every other status exits 2 because the comparison could not tell. Exit 4 means this and nothing else: exit 3 belongs to a refused client. That includes the first run of a rolling comparison, so write the file once before you add the flag. `--fail-on-drift` needs `--baseline-handshake`. A nonzero `--require-hybrid` exit comes first, so a classical result still exits 1 and a refused client still exits 3. A write that fails is reported on stderr as `handshake_write_failed` and exits 2 whatever the result, like a failed metrics write. That includes a path that names no file, such as the empty value of an unset shell variable. So under `--require-hybrid` a classical result exits 2 and not 1, and a refused client exits 2 and not 3, when the record or the metrics file cannot be written. The result itself is still in the printed JSON.

**In a managed job and in the report.** `pqtls-run` keeps its own exit codes, and the probe's exit 4 never becomes one of them. For a probe job with `--fail-on-drift`, a changed server is managed exit 1 with `reason: handshake_drift` and a comparison that could not tell is managed exit 2 with `reason: handshake_not_compared`. As in the probe itself, a nonzero `--require-hybrid` exit comes first: a classical or refused result then fails the job with managed exit 1 or 3, and the comparison is not read. Its finding stays in the job's evidence. A failed write is managed exit 2 with `reason: handshake_write_failed` whatever the result. `pqtls-report` shows the status as `handshake drift` in the probe panel when `probe.json` carries it, and accepts exit 4 in `probe.exit` for `server_changed`. For a hybrid result with that exit the panel keeps the state `Hybrid`, and so does the `states` line that `pqtls-report` prints. The panel's message says that the drift gate failed, and the HTML report marks the `handshake drift` row. Beside a classical result the panel is `Classical` either way, and the row is not marked. It shows an exit 2 beside a hybrid or classical result as `Incomplete`, whatever the comparison said, because a failed write exits 2 as well. A refused probe keeps `status: refused` and managed exit 3 when the server side changed too, and its panel stays `Refused` with exit 0, 3 or 4.

The file is replaced atomically. A new file gets the process's default permissions, and an existing file keeps its own. A symbolic link at that path is replaced by a regular file, and the file it pointed to is left as it was.

The path must not be the file that `--ca-file`, `--metrics-file` or `--retry-config` names, or the file that the environment variable `SSL_CERT_FILE` or `SSLKEYLOGFILE` names, however the path is spelled. Such a run stops with exit 2 before it connects, and nothing is written. The same path for `--baseline-handshake` and `--write-handshake` is the rolling comparison above and stays allowed.

Limits of the comparison:

- The extension orders, the ClientHello digest and the retry request are read through `SSLContext._msg_callback`, a private CPython hook. The probe takes the hook off the connection as soon as the server has said whether it asks for a client certificate, so nothing after the server's Finished is read through it. On a runtime without it they are written as `null`. The comparison then lists them under `not_compared` and reports `incomplete`. It does not count them as changed, and on such a runtime it never reports `server_changed`, because it cannot rule out a change of the probe.
- It needs a fixed client. It reads the replies to this probe's offer. It does not fingerprint other clients, and a browser that shuffles its own extension order cannot be compared this way.
- An address served by terminators with different TLS stacks or settings can alternate between runs.
- Certificates are not compared. A routine renewal would otherwise read as drift.
- It writes no metric and has no alert rule. The finding is in the JSON output and the exit code.
- Its tests use a loopback Python and OpenSSL server. On 2026-12-07, from one network path, four consecutive runs against each of two public HTTPS sites compared as `none`. The runs were seconds apart, not a day apart. Both sites sent their ServerHello extensions in the order 51, 43, where the loopback OpenSSL server sends 43, 51. No real load balancer or CDN change has been observed.
- The tests ran on Linux (WSL2 Ubuntu). On Windows 11 with CPython 3.15.1 and OpenSSL 3.5.9, the tests of these options (`tests/test_handshake.py` and `tests/test_mtls_handshake.py`) ran on 2026-12-14: 224 passed and 10 were skipped, because they need symbolic links, a named pipe, POSIX permission bits or other things Windows does not give an ordinary account. A script outside the suite tried what Windows does differently. A record that is read-only, or held open by another program, is not replaced: the write fails with a permission error, which `pqtls-check` reports as `handshake_write_failed`, and no pending file is left beside the record. The guard for the certificate and key files held in eleven Windows spellings of the same path, among them upper case, a short 8.3 name, a trailing dot and a hard link.

## Export the existing pytest check

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` can still point at a separate capable helper interpreter. Without `--pqtls-metrics-file`, pytest emits no telemetry. With it, only the controller writes the final snapshot, including counts from xdist workers. If a worker exits abnormally or an expected fixture observation never arrives, the snapshot retains all delivered counts and adds one inconclusive observation for the incomplete session. That snapshot cannot verify hybrid-only operation, even if all delivered handshakes were hybrid. Select the integration tests representing the workload. The prototype's own intentional fallback and trust-failure tests will produce those observations if included. An unrelated application assertion still fails pytest normally but does not make complete fixture evidence inconclusive.

## Metrics

| Metric | What a sample means |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge counting observations in the last run. Result is hybrid, classical, inconclusive or refused. An endpoint check yields one observation. For the fixture, a completed request-bearing connection yields one observation. Handshake failures and fixtures with no evidence contribute to inconclusive. A client handshake that the server refused counts as refused, for the `deployed_endpoint` and `client_fixture` checks. A mixed run can report multiple outcomes. Snapshots written by 0.10.1 and earlier have no `refused` series. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix completion time. Use this gauge to distinguish a newly completed check from an old snapshot that is still being scraped. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Elapsed endpoint check time including connection establishment, or elapsed pytest session time for the fixture. |

`check` is either `deployed_endpoint` or `client_fixture`. Keep one producer and one target per service/environment/check identity. Use separate stable service names for independently monitored endpoints. Hostnames, URLs, pipeline IDs, commits, users and raw error messages are omitted from metric labels. Keep detailed diagnostics in the JSON job artifact. These samples represent synthetic checks and test traffic. Actual end-user hybrid adoption requires separate traffic measurements from the TLS terminator.

## Drift monitoring

For independent on-disk and runtime policy alerts, install the [optional drift check](../nginx/DRIFT.md). Register expected checks under the stable `policy_drift` identity for missing-run alerts.

## Connect to Prometheus and Alertmanager

To route toolkit alerts to a channel and receive recovery messages, follow the [optional Slack setup](slack/README.md).

**Persistent runner.** If the host already runs Node Exporter, set the metrics path to a unique `.prom` file in its configured textfile collector directory. The tool replaces the file atomically. Use a distinct path per service, environment and check. On a shared filesystem, serialize writes for each identity.

**Ephemeral CI runner.** The included [GitLab template](../ci/gitlab-pqtls.yml) can publish each result to a Prometheus Pushgateway via HTTPS PUT. Without `PQTLS_PUSHGATEWAY`, it keeps local CI artifacts only. Configure the runner's gateway access and trust roots. Configure Prometheus to scrape the gateway, then load the rule files below. The platform team can put the installed wheel, Python runtime and curl in its shared CI image. Example job after including the template:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Declare the `verify` stage between staging deployment and promotion. The deploy job exports `DEPLOYED_URL` using a dotenv report. Supply the gateway URL through platform configuration. Enable the gate with `PQTLS_ENFORCE=1` when appropriate. Keep the runner network path and authentication consistent between runs. On decommission, remove the retired service's inventory rule and gateway group or textfile.

Load [pqtls.rules.yml](pqtls.rules.yml) through Prometheus `rule_files`. For scheduled checks, copy [expected.example.yml](expected.example.yml) and register the service/environment/check identities you actually expect. Connect Prometheus to your existing Alertmanager and route the alerts by `severity` and `service`.

| Alert | Trigger and operator action |
| --- | --- |
| `PQTLSHybridRegression` | High. A fresh check observed classical exchange after a recorded hybrid-only run for the same identity within the previous 24 hours. Inspect the deployment and its TLS configuration. |
| `PQTLSClassicalObserved` | Warning. A fresh check saw classical exchange without that recent verified baseline. Review migration coverage. This alert is suppressed while the regression alert applies. |
| `PQTLSCheckInconclusive` | Warning. A fresh run includes a failed handshake or missing evidence. Read the probe JSON or pytest failure for the cause. |
| `PQTLSClientRefused` | Warning. The latest recent run has a refused observation: the server refused the client's certificate after a completed handshake. Read `reason` and `alert` in the probe JSON or the fixture's failure message for the cause. |
| `PQTLSCheckMissing` | Warning. An expected check has no sample newer than 30 minutes, continuously for 5 minutes. This also covers a registered check that has never reported. Check the runner, publishing and scraping. |

The included thresholds assume a periodic check about every 10 minutes. A deploy-only job can legitimately be quiet for days. Register it for missing-data alerts only if you also give it a regular cadence, or adjust the windows to its schedule. The recorded series `pqtls:verified_hybrid` is not set while `refused` is above zero. If you keep an old copy of `pqtls.rules.yml` and write new snapshots, a fixture run that had both a hybrid and a refused handshake would still be recorded as `pqtls:verified_hybrid`, so update the rules file together with the toolkit. Fresh observations clear the corresponding condition on rule evaluation. Snapshot collection can miss a short-lived transition between scrapes; CI JSON artifacts preserve each execution.

## Verify the rules

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

The scenarios cover first classical observation, confirmed regression, recovery, an inconclusive observation, a refused client, a stale snapshot and a service that never reported. To chart current coverage in Grafana, use a Prometheus table of `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. For check age in seconds use `time() - pqtls_last_run_timestamp_seconds`.

References: [Prometheus batch-job metrics](https://prometheus.io/docs/practices/pushing/), [alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
