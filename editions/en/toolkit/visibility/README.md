# Dashboard and deployment reports

## Live Grafana dashboard

On a Linux host with Docker Compose and Python 3, run `sh visibility/start.sh` from the extracted toolkit. Sign in as `admin` using the initial password in `visibility/.env`. Open **TLS migration evidence** at `http://127.0.0.1:3000/d/pqtls-overview`. The start script provisions Grafana, Prometheus and a textfile exporter on loopback. Keep the environment file private. Persistent volumes retain the Grafana and Prometheus data. Use `docker compose stop` in the visibility directory to stop the stack.

Start the Rust collector on the same host alongside NGINX. Its default scrape address is `127.0.0.1:9469`. Set the service/environment labels in `visibility/prometheus/collectors.json` and the expected checks in `visibility/prometheus/expected.rules.yml`. Send fixture, endpoint and drift snapshots to separate `.prom` files in `visibility/snapshots/`, or set `PQTLS_SNAPSHOT_DIR` to an existing readable directory before starting. Use the same service and environment when creating the snapshots. Restart Prometheus after editing its rules. The example inventory is uploads-api/staging.

The dashboard covers fixture and endpoint observations, disk/runtime drift, evidence age, live traffic, classical share, source/scrape health and missing expected checks. Panels need evidence from the configured sources. For an existing Grafana instance, import `grafana/dashboards/pqtls.json` from this directory, provision a Prometheus source with UID `pqtls-prom`, and merge the scrape jobs and inventory rules into your Prometheus. Loopback URLs in the supplied compose setup assume Linux host networking.

## One HTML and PDF per deployment

Install the wheel with the reports extra, including ReportLab. Gather the following files from the same deployment in a fresh evidence directory. Keep original process exit codes, even for failed checks. All optional sources can be omitted. Omissions appear in both reports.

| Source | Input files |
|---|---|
| Fixture | `fixture.prom` from pytest and `fixture.exit` containing the pytest exit code |
| Endpoint probe | `probe.prom` and `probe.exit`; optional `probe.json` from stdout |
| Drift check | `drift.prom` and `drift.exit`; optional `drift.json` from stdout |
| Collector | `collector.prom` from one successful scrape of the intended collector and `collector.time` containing its capture time in Unix seconds |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Open `report.html` in a browser, share `report.pdf`, or inspect `report.json`. The output directory must be new. A completed report can show missing, stale or incomplete evidence. The report command's status describes artifact generation; the original check statuses determine pipeline policy. The default freshness window is 1,800 seconds. Set `--max-age` to change it and `--since` to require evidence collected after a specific deployment timestamp. Collector counts cover the current process lifetime; use Grafana's time-window panels to see traffic changes.

For GitLab, set `PQTLS_REPORTS=1` on a job that extends the packaged `.pqtls-check` template and install the reports extra in its runner image. The job writes HTML, PDF and JSON under its retained `pqtls-result/` artifacts. Set `PQTLS_EXTRA_EVIDENCE` to the artifact directory from trusted fixture, drift and collector jobs for that same deployment. The job obtains the endpoint evidence itself. The templates and example reports require no messages to an external workspace.
