---
name: pqtls-integrate
description: Adapt PQ-TLS to an existing application, staging deployment, or CI pipeline. Choose a client fixture, endpoint probe, or live NGINX collector and preserve the evidence.
---

# Integrate the toolkit into a project

Inspect the destination repository's client construction, dependency manager, test command, CI artifacts and TLS termination point. Choose the smallest change that answers the user's question. Paths beginning with `pytest-pqtls/` below refer to the PQ-TLS repository.

**Application test.** Install the 0.10.0 wheel from the v0.10.0 release, verified as in `docs/first-run.md`, as a test dependency using the project's existing dependency workflow. Adapt `pytest-pqtls/examples/test_upload.py` to call the real client factory. Supply `pq_tls_server.url` and `pq_tls_server.ca_file` through the application's normal test configuration. Use a fresh connection, send a representative GET or fixed-length POST, check the response, then call `pq_tls_server.assert_hybrid_key_exchange()`. Keep the client's normal group selection and hostname verification. A separate helper interpreter can run the fixture while the application stays on its own Python.

**Staging check.** For the team's designated staging origin, use the installed `pqtls-check`. Choose service/environment labels used by the deployment. Set `STAGING_ORIGIN`, `SERVICE` and `ENVIRONMENT` before the command below and run it from a fresh job artifact directory.

```sh
pqtls-check "$STAGING_ORIGIN" --service "$SERVICE" --environment "$ENVIRONMENT" --metrics-file probe.prom > probe.json
```

Report-only mode can return zero for a classical or inconclusive finding. Read the JSON. Where the intended CI policy requires hybrid, add `--require-hybrid` and preserve the process exit (0 hybrid, 1 classical, 2 inconclusive or error) before artifact handling. Private CAs use `--ca-file`. To test whether the endpoint enforces hybrid-only, consult `pytest-pqtls/nginx/DRIFT.md` for its separate controls.

**Traffic and reports.** For live NGINX request counts, follow `pytest-pqtls/collector/README.md` at the actual terminator. For GitLab, adapt `pytest-pqtls/ci/gitlab-pqtls.yml`. Use `pytest-pqtls/visibility/README.md` for snapshot names, original exit files, and per-deployment report generation. Keep each deployment's evidence in its own directory.

Run the changed test or job locally where possible. Summarize the patch, the client's observed group or probe result, and which deployment step still needs the team's environment.
