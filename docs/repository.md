# Repository map

Paths below start at the repository root. The Python and Rust tooling share the `pytest-pqtls/` project directory.

| Path | Contents and responsibility |
|---|---|
| `README.md`, `docs/` | Project overview, documentation index, philosophy, architecture, first-run guide and repository navigation. |
| `mkdocs.yml`, `docs/mkdocs/`, `docs/assets/`, `.github/workflows/docs-site.yml` | HTML documentation site: configuration, build hook, landing page, theme overrides, language picker, Quick help script, flag icons, artwork, pinned build tools and the GitHub Pages workflow. The README banner and the documentation diagrams are hand-written SVG files in `docs/assets/` and `docs/assets/diagrams/`; the README and site buttons are in `docs/assets/buttons/` and the language flags in `docs/assets/flags/`. The build output `site/` is ignored. |
| `docs/milestones/` | 0.10.0 plan, test evidence, release inventory and licence audits. |
| `ROADMAP.md`, `CHANGELOG.md`, `LIMITATIONS.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `ACCESSIBILITY.md`, `LICENSE`, `CITATION.cff` | Direction, what changed in each release, release boundaries, development process, expected conduct, vulnerability reporting, accessibility guide, redistribution terms and how to cite the project. |
| `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`, `.github/dependabot.yml` | Issue forms for bugs, accessibility barriers and feature requests, links for private security reports and the documentation, the pull request checklist, and weekly update proposals for the pinned GitHub Actions. |
| `.github/actions/pqtls-pr-check/` | Composite GitHub Action for the pull-request gate. |
| `.github/workflows/tests.yml`, `pytest-pqtls/conftest.py` | Continuous integration for the Python suite on Python 3.10 to 3.15, for the Rust collector, for the checks against a test NGINX (mutual TLS, the policy profiles, runtime drift and the collector's live scenario) and for the alert rule tests, and the test setting that skips or requires the hybrid TLS tests. |
| `.github/workflows/publish.yml` | Uploads a release's wheel to PyPI after checking it against the release checksums. Started by hand. It has not been run yet, and the package is not on PyPI. |
| `pytest-pqtls/pyproject.toml`, `pytest-pqtls/dist/` | Python package metadata, six CLI entry points and the wheels of earlier releases. The 0.10.0, 0.10.1, 0.11.0 and 0.11.1 wheels are attached to their [releases](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases); 0.8.0 is retained for archived edition instructions. |
| `pytest-pqtls/src/pytest_pqtls/discovery/` | Source traversal, Python and Spring recognition, finding records, origin mapping, scan-and-check orchestration, terminal presentation, SARIF and CycloneDX CBOM export, cryptography and infrastructure inventory, packet capture reader and MCP tools. |
| `pytest-pqtls/src/pytest_pqtls/` | Fixture plugin and TLS helper, endpoint probe, drift checker, metrics, runner, retries, job queue, reports, SSH, mail and PostgreSQL protocol checks, ACVP known-answer controls and the PR gate. |
| `pytest-pqtls/tests/`, `pytest-pqtls/examples/` | Python regression suites, the upload fixture example and the small orders service used in the first-run guide. |
| [`examples/cloud/`](../examples/cloud/README.md) | AWS, Google Cloud and Azure templates, offline validation and original loopback samples. The companion retains its vendored 0.8.0 wheel. |
| `pytest-pqtls/discovery/`, `pytest-pqtls/execution/`, `pytest-pqtls/protocols/` | User-facing CLI references and sample deployment/runner configuration. |
| `pytest-pqtls/collector/` | Rust crate, tests, log formats and alert rules. Build the collector from source. The collector is versioned on its own. PQ-TLS 0.11.0 comes with collector 0.9.0, which also counts fresh and resumed sessions apart. |
| `pytest-pqtls/nginx/` | Optional TLS policy profiles, drift guide and local integration tests. |
| `pytest-pqtls/monitoring/`, `pytest-pqtls/visibility/`, `pytest-pqtls/ci/` | Prometheus and Slack configuration, Grafana dashboard and Compose stack, GitLab job template. |
| `local-example/` | Captured loopback evidence and the HTML, JSON and PDF reports generated from it. |
| `verification/`, `SHA256SUMS` | Versioned test and editorial evidence, dashboard query cases and the original 0.9.1 archive manifest. |
| `editions/` | Fifteen archived documentation editions. Each has Markdown, PDF and configuration companions. |
| `AGENTS.md`, `CLAUDE.md`, `.agents/`, `.claude/`, `.codex/`, `.cloud/` | Agent instructions and navigation for explanation, demo, integration and development. |

**Example change.** To add support for another FastAPI declaration, start in `discovery/python_source.py` under the Python source tree. Add positive and negative source examples in `tests/test_discovery.py`, update the coverage table in the discovery guide, then exercise the installed `pqtls-scan` command. [Contributing](../CONTRIBUTING.md)
