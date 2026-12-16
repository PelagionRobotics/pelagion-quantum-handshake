---
name: pqtls-develop
description: Develop or review changes to PQ-TLS source, CLI behavior, NGINX collector, reporting, or Grafana provisioning; select and run the matching regression checks.
---

# Develop the toolkit

Work in `pytest-pqtls/` at the repository root. Read `pyproject.toml` for package entry points and `TESTING.md` for runtime requirements. Use the prepared project environment. When the checkout instructions authorize provisioning, install the current test extra in editable mode so the checks import the source you edit.

```sh
python -m pip install -e '.[test]'
python -c "import pytest_pqtls; print(pytest_pqtls.__file__)"
```

Confirm the printed path points into this checkout's `src/`. Keep change-specific tests close to the affected component.

| Change | First check from the toolkit directory |
|---|---|
| Pytest client fixture or helper | `python -m pytest -q tests/test_fixture.py tests/test_fixture_mtls.py examples/test_upload.py examples/test_upload_mtls.py` |
| Endpoint probing or drift, with or without client certificates | `python -m pytest -q tests/test_probe.py tests/test_handshake.py tests/test_hybrid_only_offer.py tests/test_drift.py tests/test_client_auth.py tests/test_mtls_probe.py tests/test_mtls_drift.py tests/test_mtls_handshake.py` |
| Source scan, `pqtls-scan-check` or the MCP server | `python -m pytest -q tests/test_discovery.py tests/test_mcp.py tests/test_mtls_scan_check.py tests/test_mtls_mcp.py` |
| Runner, queue or retry behavior | `python -m pytest -q tests/test_execution.py tests/test_handshake.py tests/test_hybrid_only_offer.py` |
| Reporting or metrics | `python -m pytest -q tests/test_reporting.py tests/test_telemetry.py tests/test_handshake.py tests/test_hybrid_only_offer.py` |
| Opt-in protocol checks (recorded SSH, loopback mail and PostgreSQL) | `python -m pytest -q tests/test_protocol_ssh.py tests/test_protocol_mail.py tests/test_protocol_postgres.py` |
| Rust log collector | `cargo test --manifest-path collector/Cargo.toml --locked` |
| Prometheus alert rules | `promtool test rules monitoring/pqtls.rules.test.yml` and `promtool test rules collector/examples/pqtls-live.rules.test.yml` |

Run `python -m pytest -q tests examples` for changes that cross Python components. With an older application interpreter, pass `--pqtls-python=/absolute/path/to/python3.15` for the capable fixture helper. For dashboard changes, use the shipped query cases in `../verification/dashboard-promql.yml` and the dashboard setup in `visibility/README.md`; a rendered browser check is a separate result.

Report the command, interpreter and TLS backend for TLS tests, counts of passes/skips, and any untested path. When packaging a software change, rebuild the wheel from the edited source, test the packaged entry point, and refresh the release checksums. The current test scope and open items are in `../LIMITATIONS.md` and `../docs/development-queue.md`.
