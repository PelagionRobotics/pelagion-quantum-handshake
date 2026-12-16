# Dashboard and deployment reports

## Live Grafana dashboard (separate opt-in showcase)

On a Linux host with Docker Compose and Python 3, run `sh visibility/start.sh` from the toolkit directory. Sign in as `admin` using the initial password in `visibility/.env`. Open **TLS migration evidence** at `http://127.0.0.1:3000/d/pqtls-overview`. The start script provisions Grafana, Prometheus and a textfile exporter on loopback. Keep the environment file private. Persistent volumes retain the Grafana and Prometheus data. Use `docker compose stop` in the visibility directory to stop the stack.

The showcase uses the upstream [Grafana OSS 13.3.0 image](https://grafana.com/grafana/download/13.3.0?edition=oss&platform=docker), `grafana/grafana:13.3.0`. Before startup, `docker compose pull --policy missing grafana` fetches the configured image from upstream only if it is missing locally. Grafana's default license is AGPL-3.0-only, with component-specific terms and original notices; see the tagged [LICENSE](https://github.com/grafana/grafana/blob/v13.3.0/LICENSE) and [LICENSING.md](https://github.com/grafana/grafana/blob/v13.3.0/LICENSING.md). The upstream image carries its own notices, and users can obtain the corresponding Grafana source from the [upstream v13.3.0 source tree](https://github.com/grafana/grafana/tree/v13.3.0). This repository provides its own dashboard and provisioning configuration, not Grafana source, runtime, or image bytes. Grafana is not a dependency of core reporting and is outside the core wheel and core image payload; the release payload audit is recorded in the [0.10.0 test evidence](../../docs/milestones/m02f2dc0b/test-evidence.md#retention-and-license-boundary).

Start the Rust collector on the same host alongside NGINX. Its default scrape address is `127.0.0.1:9469`. Set the service/environment labels in `visibility/prometheus/collectors.json` and the expected checks in `visibility/prometheus/expected.rules.yml`. Send fixture, endpoint and drift snapshots to separate `.prom` files in `visibility/snapshots/`, or set `PQTLS_SNAPSHOT_DIR` to an existing readable directory before starting. Use the same service and environment when creating the snapshots. Restart Prometheus after editing its rules. The example inventory is uploads-api/staging.

The dashboard covers fixture and endpoint observations, disk/runtime drift, evidence age, live traffic, classical share, source/scrape health and missing expected checks. Panels that plot every result show `refused` as a fourth series with an automatic colour. Panels need evidence from the configured sources. For an existing Grafana instance, import `grafana/dashboards/pqtls.json` from this directory, provision a Prometheus source with UID `pqtls-prom`, and merge the scrape jobs and inventory rules into your Prometheus. Loopback URLs in the supplied compose setup assume Linux host networking.

## HTML and JSON per deployment

Use an environment with PQ-TLS installed. Core reporting requires neither ReportLab nor Grafana. Gather the following files from the same deployment in a fresh evidence directory. Keep original process exit codes, even for failed checks. All optional sources can be omitted. Omissions appear in both reports.

| Source | Input files |
|---|---|
| Fixture | `fixture.prom` from pytest and `fixture.exit` containing the pytest exit code |
| Endpoint probe | `probe.prom` and `probe.exit`; optional `probe.json` from stdout |
| Drift check | `drift.prom` and `drift.exit`; optional `drift.json` from stdout |
| Collector | `collector.prom` from one successful scrape of the intended collector and `collector.time` containing its capture time in Unix seconds |

```sh
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

The new output directory contains exactly `report.html` and `report.json` on success; a failed write does not publish a partial report. Open the HTML in a browser or inspect the JSON directly. A completed report can show missing, stale or incomplete evidence. The report command's status describes artifact generation; the original check statuses determine pipeline policy. The default freshness window is 1,800 seconds. Set `--max-age` to change it and `--since` to require evidence collected after a specific deployment timestamp. Collector counts cover the current process lifetime; use Grafana's time-window panels to see traffic changes. Existing PDFs and the archived wheel remain historical evidence.

The JSON files `probe.json` and `drift.json` are optional. When one is there, it has to agree with the metrics snapshot and with itself, or its section is shown as `Incomplete` with the reason. The result of a probe must match its group and its reason, so `hybrid` beside the group `X25519` is a contradiction. An outcome of `--offer-hybrid-only` belongs only to a `classical` result. The overall status of a drift check must match its disk and runtime results. An empty JSON object counts as a file that does not agree. The 0.10.1 wheel and earlier wheels show such evidence as `Hybrid` or `Match`.

A probe or fixture run in which the server refused the client's certificate after the handshake shows as `Refused`. For a run with several observations the order is Classical, then Refused, then Inconclusive, then Hybrid. A probe snapshot with `refused` must come with exit code 0 or 3, or with 4 when its handshake comparison reports `server_changed`, and a fixture run with 0 or 1; anything else is shown as `Incomplete`. The probe panel also shows `alert` and `client_certificate`. Snapshots written by 0.10.1 and earlier have no `refused` series and are read as before.

For GitLab, set `PQTLS_REPORTS=1` on a job that extends the packaged `.pqtls-check` template and has PQ-TLS installed in its runner image. The job writes HTML and JSON under its retained `pqtls-result/` artifacts. Set `PQTLS_EXTRA_EVIDENCE` to the artifact directory from trusted fixture, drift and collector jobs for that same deployment. The job obtains the endpoint evidence itself. The templates and example reports require no messages to an external workspace.

## Verify the reports end to end

From the toolkit directory, use a Python that reports the negotiated TLS group (such as Python 3.15 with OpenSSL 3.5) with PQ-TLS and its test dependencies installed, an NGINX built with HTTP SSL support and an OpenSSL that offers the hybrid group, and a collector binary. Choose a new, empty output directory:

```sh
/path/to/python visibility/verify.py \
  --nginx /path/to/nginx \
  --collector /path/to/pqtls-collector \
  --out /path/to/new-visibility
```

The harness checks that the collector path resolves to an executable file before it starts fixtures. Pass the collector binary explicitly when you want to check a particular build, for example one whose SHA-256 you recorded. If `--collector` is omitted, the harness uses `collector/target/release/pqtls-collector`, the output of `cargo build --release --locked --manifest-path collector/Cargo.toml`. `--report-python` optionally selects another interpreter with PQ-TLS installed. The harness writes `report/report.html` and `report/report.json` and checks for Hybrid fixture and probe, Match drift, and Observed collector states.

This harness does not check the Grafana dashboard or the release payload. For 0.10.0 those were separate checks: the dashboard was rendered on loopback with populated and missing evidence and checked with the keyboard and through the accessibility tree in the isolated showcase, and the release payload was audited and core reporting was run with ReportLab unavailable. Both are recorded in the [0.10.0 test evidence](../../docs/milestones/m02f2dc0b/test-evidence.md). Running this harness does not repeat them.
