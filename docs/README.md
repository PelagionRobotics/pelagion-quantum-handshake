# Documentation

Start with the question you need to answer. The current project documentation is Markdown. The [language editions](../editions/README.md) preserve the earlier field guides and their companion PDFs.

For a stationary CLI display, text-based reports or help reporting a barrier, see the [accessibility guide](../ACCESSIBILITY.md).

Maintain current guidance in Markdown and preserve the archived PDFs in place. The project overview features one captured loopback report. Generate a new PDF only for an explicitly requested release or deployment report, using that run’s evidence in a fresh output directory. A new language edition also adds its own PDFs. [Contribution policy](../CONTRIBUTING.md#documentation-and-pdfs)

## Browse the documentation as HTML

The same Markdown builds into a searchable HTML site with [MkDocs](https://www.mkdocs.org/) and the Material theme. Every push to `main` publishes it to GitHub Pages at <https://pelagionrobotics.github.io/pelagion-quantum-handshake/>. [Site workflow](../.github/workflows/docs-site.yml)

To build or preview the site yourself, run these commands from the repository root with Python 3.11.5 or later. The toolkit itself still supports 3.10, but the pinned site tools do not. On Windows, use `.venv-docs\Scripts\python.exe`.

```sh
python -m venv .venv-docs
.venv-docs/bin/python -m pip install -r docs/mkdocs/requirements.txt
.venv-docs/bin/python -m mkdocs serve
```

`mkdocs serve` shows the site at `http://127.0.0.1:8000/` and reloads after edits. `mkdocs build` writes the site to `site/`, which Git ignores. The build is prepared for offline use, so you can also open `site/index.html` from disk or share the folder.

Every page has a **Languages** button with flags for the 15 field guide editions and a **Quick help** button. Quick help is a short list of curated answers in [`site.js`](assets/site.js) that links to the source page. It runs in the browser, sends nothing anywhere and is not an AI model; questions it cannot answer go to the site search. The build warns when one of its links points to a missing page or anchor.

The build currently reports one warning, for a link to the `pytest-pqtls/examples/orders` directory, which only GitHub can display. Any other warning is a broken link or anchor, and the site workflow fails on it. [Site configuration](../mkdocs.yml) · [Pinned build tools and their terms](mkdocs/requirements.txt)

## Understand the project

| Goal | Guide |
|---|---|
| See every feature and every supported service in one picture | [Feature map](../README.md#what-is-in-the-toolkit) · [Works with](../README.md#works-with) |
| Understand the purpose and the evidence model | [Philosophy](philosophy.md) |
| Learn why key exchange comes first and which runtime versions support the hybrid group | [Readiness basics](readiness-basics.md) |
| Follow a finding from source to a deployment | [Architecture and data flow](architecture.md) |
| Find the relevant implementation, tests or docs | [Repository map](repository.md) |
| Try a real scan using only bundled example source | [First run](first-run.md) |
| Assess suitability for your environment | [Limitations](../LIMITATIONS.md) and [roadmap](../ROADMAP.md) |
| Audit your own project for readiness with a coding agent | [Coding-agent workflows](../AGENTS.md) |
| Check the 0.11.1 wheel and see what changed | [0.11.1 release checks](../verification/0.11.1.md) |
| Review the locally verified 0.10.0 wheel | [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md) and [release inventory](milestones/m02f2dc0b/release-inventory.md) |

## Operate a deployment

| Task | Guide |
|---|---|
| Map a service directory or an environment key to an origin | [Discovery and combined checks](../pytest-pqtls/discovery/README.md) |
| Exercise an actual application HTTP client | [Pytest fixture and example](../pytest-pqtls/README.md) |
| Check a deployed TLS endpoint and export snapshots | [Probe and Prometheus](../pytest-pqtls/monitoring/README.md) |
| Check an endpoint that asks for a client certificate | [Client certificates](../pytest-pqtls/README.md#check-an-endpoint-that-asks-for-a-client-certificate) and [NGINX with client certificates](../pytest-pqtls/nginx/README.md#require-client-certificates-with-nginx) |
| Notice when a server's handshake changes, or follow up a classical result | [Compare two runs](../pytest-pqtls/monitoring/README.md#compare-two-runs) and [the hybrid-only offer](../pytest-pqtls/monitoring/README.md#after-a-classical-result-offer-the-hybrid-group-alone) |
| Enable preferred or required hybrid groups on NGINX | [TLS profiles](../pytest-pqtls/nginx/README.md) |
| Compare an approved baseline with disk and runtime | [Policy drift](../pytest-pqtls/nginx/DRIFT.md) |
| Observe request traffic and collector health | [Rust collector](../pytest-pqtls/collector/README.md) |
| Run checks on events, queue work or configure retries | [Execution](../pytest-pqtls/execution/README.md) |
| Set up the dashboard and generate deployment reports | [Visibility](../pytest-pqtls/visibility/README.md) |
| Find earlier AWS, Google Cloud and Azure templates and loopback examples | [Cloud examples archive](../examples/cloud/README.md) |
| Deliver alerts or attach a check to a pipeline | [Slack routing](../pytest-pqtls/monitoring/slack/README.md) and [GitLab job](../pytest-pqtls/ci/gitlab-pqtls.yml) |

## Develop and verify

- [Contribution guide](../CONTRIBUTING.md) and [coding-agent workflows](../AGENTS.md)
- [Capability requirements](capability-requirements.md) and [prioritized development queue](development-queue.md)
- [0.9.1 onboarding handoff](agent-handoff.md) and [local setup record](local-setup.md)
- [Validation and runtime requirements](../pytest-pqtls/TESTING.md)
- [Test counts, coverage and tested Python versions](../pytest-pqtls/TESTING.md#what-the-suite-contains)
- [0.9.1 release checks](../verification/0.9.1.md), [0.9.0 discovery verification](../verification/discovery.md), and [earlier integration evidence](../verification/verification.md)
- [MIT license](../LICENSE) and original archive manifests for [0.9.1](../SHA256SUMS) and the [cloud examples](../examples/cloud/SHA256SUMS)

The public repository's history starts from a snapshot taken on 2026-12-07. Commits, branches and local `.temp/` receipts named in the release and milestone records belong to the earlier private development history.
