# Dashboard and deployment reports

## Live Grafana dashboard (separate opt-in showcase)

On a Linux host with Docker Compose and Python 3, run `sh visibility/start.sh` from the extracted toolkit. Sign in as `admin` using the initial password in `visibility/.env`. Open **TLS migration evidence** at `http://127.0.0.1:3000/d/pqtls-overview`. The start script provisions Grafana, Prometheus and a textfile exporter on loopback. Keep the environment file private. Persistent volumes retain the Grafana and Prometheus data. Use `docker compose stop` in the visibility directory to stop the stack.

The showcase uses the upstream [Grafana OSS 13.3.0 image](https://grafana.com/grafana/download/13.3.0?edition=oss&platform=docker), `grafana/grafana:13.3.0`. Before startup, `docker compose pull --policy missing grafana` fetches the configured image from upstream only if it is missing locally. Grafana's default license is AGPL-3.0-only, with component-specific terms and original notices; see the tagged [LICENSE](https://github.com/grafana/grafana/blob/v13.3.0/LICENSE) and [LICENSING.md](https://github.com/grafana/grafana/blob/v13.3.0/LICENSING.md). The upstream image carries its own notices, and users can obtain the corresponding Grafana source from the [upstream v13.3.0 source tree](https://github.com/grafana/grafana/tree/v13.3.0). This repository provides its own dashboard and provisioning configuration, not Grafana source, runtime, or image bytes. Grafana is not a dependency of core reporting and is outside the core wheel and core image payload boundary; the exact candidate payload audit is a Phase 2 check.

Start the Rust collector on the same host alongside NGINX. Its default scrape address is `127.0.0.1:9469`. Set the service/environment labels in `visibility/prometheus/collectors.json` and the expected checks in `visibility/prometheus/expected.rules.yml`. Send fixture, endpoint and drift snapshots to separate `.prom` files in `visibility/snapshots/`, or set `PQTLS_SNAPSHOT_DIR` to an existing readable directory before starting. Use the same service and environment when creating the snapshots. Restart Prometheus after editing its rules. The example inventory is uploads-api/staging.

The dashboard covers fixture and endpoint observations, disk/runtime drift, evidence age, live traffic, classical share, source/scrape health and missing expected checks. Panels need evidence from the configured sources. For an existing Grafana instance, import `grafana/dashboards/pqtls.json` from this directory, provision a Prometheus source with UID `pqtls-prom`, and merge the scrape jobs and inventory rules into your Prometheus. Loopback URLs in the supplied compose setup assume Linux host networking.

## HTML and JSON per deployment

Use an environment with the current candidate installed. Core reporting requires neither ReportLab nor Grafana. Gather the following files from the same deployment in a fresh evidence directory. Keep original process exit codes, even for failed checks. All optional sources can be omitted. Omissions appear in both reports.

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

For GitLab, set `PQTLS_REPORTS=1` on a job that extends the packaged `.pqtls-check` template and uses the current candidate in its runner image. The job writes HTML and JSON under its retained `pqtls-result/` artifacts. Set `PQTLS_EXTRA_EVIDENCE` to the artifact directory from trusted fixture, drift and collector jobs for that same deployment. The job obtains the endpoint evidence itself. The templates and example reports require no messages to an external workspace.

## Phase 2 verification

From the toolkit directory, use the approved group-aware Python environment with the installed candidate and test dependencies, the approved NGINX executable and the reviewed collector binary. Choose a new output directory in scratch:

```sh
/path/to/approved/python visibility/verify.py \
  --nginx /path/to/approved/nginx \
  --collector /path/to/approved/pqtls-collector \
  --out /path/to/scratch/new-visibility
```

The harness checks that the collector path resolves to an executable file before it starts fixtures. Pass the approved, hash-recorded binary explicitly for Phase 2. If `--collector` is omitted, the harness uses `collector/target/release/pqtls-collector`, the output of `cargo build --release --locked --manifest-path collector/Cargo.toml`. `--report-python` optionally selects an interpreter with the installed candidate. The harness writes `report/report.html` and `report/report.json` and checks for Hybrid fixture and probe, Match drift, and Observed collector states.

P2-T05 verifies Compose and loopback dashboard rendering with populated and missing evidence, then checks keyboard and screen-reader access in the isolated showcase. P2-T06 audits exact candidate payloads and verifies core reporting with ReportLab unavailable, separately from the dashboard. The source split does not establish those Phase 2 results.
