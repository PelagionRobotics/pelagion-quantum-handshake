# Monitor TLS migration

The package runs a one-shot check after a deployment or exports evidence collected by an existing pytest run. The two sources have distinct `check` labels. Each publishes a snapshot for a stable service and environment. Application processes require no monitoring agent or SDK.

## Try it on a deployed HTTPS service

Run from the environment with the installed wheel and Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. Replace the example URL with your service. Supply `--ca-file` for a private trust root.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

The command makes one TLS 1.3 handshake, validates the certificate chain and hostname, and prints JSON with the negotiated group, duration and bounded reason code. It sends no HTTP request. A representative classical result is `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. DNS failure, timeout, invalid certificate, TLS failure and unsuitable local runtime produce separate reason codes and the outcome `inconclusive`. A TLS-1.2-only endpoint also produces an inconclusive TLS 1.3 handshake. The probe offers one hybrid group, X25519MLKEM768, alongside three classical groups. The result describes the selected group on the tested path, including any TLS terminator.

By default all successfully reported findings return exit code 0. Add `--require-hybrid` to return 1 for a classical result or 2 for an inconclusive one. Invalid input exits 2. So does a report that cannot be written to stdout; the released 0.10.0 wheel exits 1 or 120 in that case. The metrics file is written before the policy exit, so CI can publish a failed check's evidence.

### Interpret the probe output

| JSON result and reason | Meaning and next check |
| --- | --- |
| `hybrid / negotiated` | This probe negotiated X25519MLKEM768. Read `group` for the value. |
| `classical / negotiated` | The endpoint and probe selected an offered classical group. Inspect the group policy at the terminator reached by this probe. |
| `inconclusive / certificate_verification` | Check the trust chain and the hostname in the URL. |
| `inconclusive / tls_handshake` | Negotiation failed. A TLS-1.2-only endpoint is one reproducible cause. |
| `inconclusive / dns`, `connection_error`, or `timeout` | Check name resolution, reachability, and handshake responsiveness from the probe host. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration`, or `unrecognized_group` | Check the probe interpreter, CA file, group support, and the reported group where available. |

A nonzero exit with `--require-hybrid` can still produce a complete JSON result and snapshot. An invalid command-line argument exits with code 2 before collecting evidence. Only publish a snapshot written by the current invocation. See the [validation guide](../TESTING.md) for reproduction commands and expected results.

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
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge counting observations in the last run. Result is hybrid, classical or inconclusive. An endpoint check yields one observation. For the fixture, a completed request-bearing connection yields one observation. Handshake failures and fixtures with no evidence contribute to inconclusive. A mixed run can report multiple outcomes. |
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
| `PQTLSCheckMissing` | Warning. An expected check has no sample newer than 30 minutes, continuously for 5 minutes. This also covers a registered check that has never reported. Check the runner, publishing and scraping. |

The included thresholds assume a periodic check about every 10 minutes. A deploy-only job can legitimately be quiet for days. Register it for missing-data alerts only if you also give it a regular cadence, or adjust the windows to its schedule. Fresh observations clear the corresponding condition on rule evaluation. Snapshot collection can miss a short-lived transition between scrapes; CI JSON artifacts preserve each execution.

## Verify the rules

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

The scenarios cover first classical observation, confirmed regression, recovery, an inconclusive observation, a stale snapshot and a service that never reported. To chart current coverage in Grafana, use a Prometheus table of `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. For check age in seconds use `time() - pqtls_last_run_timestamp_seconds`.

References: [Prometheus batch-job metrics](https://prometheus.io/docs/practices/pushing/), [alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
