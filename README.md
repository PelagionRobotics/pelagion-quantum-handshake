<div align="center" markdown="1">

<h1 id="pq-tls"><img src="docs/assets/pqtls-banner.svg" width="100%" alt="PQ-TLS: hybrid TLS verification"></h1>

**Verify your migration to hybrid post-quantum TLS, from source code to live traffic.**

Find it in the source → Check the handshake → Count live traffic

Version 0.11.1 · Python 3.10+ · X25519MLKEM768 · [MIT license](LICENSE) · [First run](docs/first-run.md) · [Documentation](docs/README.md) · [Release checks](verification/0.11.1.md)

**1,935 tests** · **87.9% line coverage at 0.10.1** · **Tested on Python 3.10 to 3.15** · [How it is tested](#how-it-is-tested)

[<img src="docs/assets/buttons/star-on-github.svg" height="36" alt="Star PQ-TLS on GitHub">](https://github.com/PelagionRobotics/pelagion-quantum-handshake) [<img src="docs/assets/buttons/watch-releases.svg" height="36" alt="Watch PQ-TLS releases">](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases) [<img src="docs/assets/buttons/follow-pelagion.svg" height="36" alt="Follow Pelagion on GitHub">](https://github.com/PelagionRobotics) [<img src="docs/assets/buttons/read-the-docs.svg" height="36" alt="Read the documentation site">](https://pelagionrobotics.github.io/pelagion-quantum-handshake/)

[<img src="docs/assets/flags/en.svg" width="20" height="15" lang="en" alt="English">](editions/en/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/ar.svg" width="20" height="15" lang="ar" alt="العربية">](editions/ar/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/de.svg" width="20" height="15" lang="de" alt="Deutsch">](editions/de/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/es.svg" width="20" height="15" lang="es" alt="Español">](editions/es/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/fa.svg" width="20" height="15" lang="fa" alt="فارسی">](editions/fa/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/fr.svg" width="20" height="15" lang="fr" alt="Français">](editions/fr/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/hi.svg" width="20" height="15" lang="hi" alt="हिन्दी">](editions/hi/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/ja.svg" width="20" height="15" lang="ja" alt="日本語">](editions/ja/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/ko.svg" width="20" height="15" lang="ko" alt="한국어">](editions/ko/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/nl.svg" width="20" height="15" lang="nl" alt="Nederlands">](editions/nl/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/pt-BR.svg" width="20" height="15" lang="pt-BR" alt="Português do Brasil">](editions/pt-BR/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/ru.svg" width="20" height="15" lang="ru" alt="Русский">](editions/ru/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/tr.svg" width="20" height="15" lang="tr" alt="Türkçe">](editions/tr/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/uk.svg" width="20" height="15" lang="uk" alt="Українська">](editions/uk/paper/hybrid-tls-field-guide.md) [<img src="docs/assets/flags/zh-Hans.svg" width="20" height="15" lang="zh-Hans" alt="简体中文">](editions/zh-Hans/paper/hybrid-tls-field-guide.md) · [Field guide in 15 languages](#read-it-in-your-language)

</div>

---

A team can enable hybrid key exchange, see one successful probe, and still have clients negotiating classical key exchange.

PQ-TLS helps a service team answer three questions during a migration to hybrid TLS. Which connections does our code depend on? What key exchange did our deployed endpoint negotiate? What did the clients reaching NGINX actually use?

The goal is simple: **every result should name the observer that saw it**, so a developer, an operator and a release reviewer can each check what it proves.

**What it measures.** The TLS checks report key exchange: whether a connection negotiated the hybrid group X25519MLKEM768. They do not measure signatures, so a hybrid result says nothing about the certificate's signature algorithm. [Why key exchange comes first](docs/readiness-basics.md) · [What each result proves](LIMITATIONS.md#what-each-success-proves)

**Contents:** [The toolkit at a glance](#the-toolkit-at-a-glance) · [What is in the toolkit](#what-is-in-the-toolkit) · [Works with](#works-with) · [What a result tells you](#what-a-result-tells-you) · [Try it](#try-it) · [Where it fits](#where-it-fits) · [More in the toolkit](#more-in-the-toolkit) · [How it is tested](#how-it-is-tested) · [Documentation](#documentation) · [Read it in your language](#read-it-in-your-language) · [Support the project](#support-the-project) · [Author](#author)

## The toolkit at a glance

Each tool observes one point on the path. A result describes only what that point saw.

<img src="docs/assets/diagrams/pqtls-overview.svg" width="100%" alt="Diagram: five PQ-TLS tools, each attached to the point on the request path it observes, from source code through the TLS handshake to the NGINX terminator, and the evidence they produce.">

| Question | Use | Evidence you get |
|---|---|---|
| Where does this service use HTTP? | `pqtls-scan` | Recognized routes and outbound clients, with source files and line numbers. |
| Which of those deployments negotiate hybrid TLS? | `pqtls-scan-check` | Source findings linked to verified handshake results for configured origins. Unresolved destinations stay visible. |
| What does our application client negotiate? | `pq_tls_server` | The negotiated group on connections exercised by your pytest integration test. |
| Has our deployed policy changed? | `pqtls-check` and `pqtls-drift` | A verified endpoint handshake, plus independent checks of NGINX configuration and running behavior. |
| What are clients using over time? | `pqtls-collector` | Prometheus request counts from the NGINX TLS terminator, visualized in Grafana. |

## What is in the toolkit

[![PQ-TLS feature map. Core checks: client test, endpoint probe, drift check, live traffic, source scan and NGINX policies. Around the checks: dashboard and reports, alerts and Slack, automation, inventories, more protocols and specialist tools. New in 0.11.0: five features, tested on loopback. Planned: four more. The links under the image lead to each part.](docs/assets/pqtls-feature-map.png)](docs/assets/pqtls-feature-map.png)

Select the image for full size, or open the [scalable version](docs/assets/pqtls-feature-map.svg). Each part has its own guide.

- **Core checks:** [client test](pytest-pqtls/README.md#add-it-to-an-existing-test) · [endpoint probe](pytest-pqtls/monitoring/README.md#try-it-on-a-deployed-https-service) · [drift check](pytest-pqtls/nginx/DRIFT.md) · [live traffic](pytest-pqtls/collector/README.md) · [source scan](pytest-pqtls/discovery/README.md) · [NGINX policies](pytest-pqtls/nginx/README.md)
- **Around the checks:** [dashboard and reports](pytest-pqtls/visibility/README.md) · [alerts](pytest-pqtls/monitoring/README.md#connect-to-prometheus-and-alertmanager) · [Slack](pytest-pqtls/monitoring/slack/README.md) · [event runner](pytest-pqtls/execution/README.md) · [CI checks](pytest-pqtls/ci/README.md) · [SARIF](pytest-pqtls/discovery/README.md#export-sarif) · [crypto inventory](pytest-pqtls/discovery/README.md#inventory-source-crypto) · [infrastructure inventory](pytest-pqtls/discovery/README.md#inventory-infrastructure-declarations) · [CBOM](pytest-pqtls/discovery/README.md#export-a-cyclonedx-cbom) · [SSH, mail and PostgreSQL](pytest-pqtls/protocols/README.md) · [packet captures](pytest-pqtls/discovery/PCAP.md) · [MCP server](pytest-pqtls/discovery/MCP.md) · [known-answer checks](pytest-pqtls/discovery/conformance.md)
- **New in 0.11.0:** [client certificates](pytest-pqtls/README.md#check-an-endpoint-that-asks-for-a-client-certificate) · [handshake comparison](pytest-pqtls/monitoring/README.md#compare-two-runs) · [hybrid-only offer](pytest-pqtls/monitoring/README.md#after-a-classical-result-offer-the-hybrid-group-alone) · [SSH key exchange labels](pytest-pqtls/protocols/README.md#key-exchange-labels) · [collector 0.9.0](pytest-pqtls/collector/README.md). These are tested on loopback only. Some results change for checks that use none of them: [what changes for existing checks](pytest-pqtls/README.md#what-changes-for-existing-checks). The planned items are on the [roadmap](ROADMAP.md).

## Works with

[![What PQ-TLS works with. CI: GitLab CI and GitHub Actions. Monitoring and alerts: Prometheus, Alertmanager, Grafana and Slack. TLS endpoint: NGINX and OpenSSL 3.5. Your code: pytest, FastAPI, Flask, Django and Spring. Infrastructure files, read in their JSON forms: Terraform, OpenTofu, CloudFormation, Azure ARM and Kubernetes. Clouds, as example edge templates: AWS, Google Cloud and Azure. GitHub Actions and the three clouds have a dashed outline: their live check is still open.](docs/assets/pqtls-works-with.png)](docs/assets/pqtls-works-with.png)

A solid outline means the part was checked on a local machine. A dashed outline means it is in the repository and its live check is still open: automatic pull request runs on GitHub, and the AWS, Google Cloud and Azure templates. [What was tested](LIMITATIONS.md#validation-status) · [Scalable version](docs/assets/pqtls-works-with.svg)

- **Guides:** [GitLab and GitHub](pytest-pqtls/ci/README.md) · [Prometheus and Alertmanager](pytest-pqtls/monitoring/README.md#connect-to-prometheus-and-alertmanager) · [Slack](pytest-pqtls/monitoring/slack/README.md) · [Grafana](pytest-pqtls/visibility/README.md) · [NGINX](pytest-pqtls/nginx/README.md) · [frameworks the scan reads](pytest-pqtls/discovery/README.md#read-a-finding) · [infrastructure files](pytest-pqtls/discovery/README.md#inventory-infrastructure-declarations) · [Kubernetes manifests](pytest-pqtls/discovery/cluster-inventory.md) · [cloud examples](examples/cloud/README.md)

## What a result tells you

**Packaged sample, not a live measurement.** In the archived loopback example, the endpoint probe negotiated **X25519MLKEM768**. The NGINX collector observed **two hybrid requests and one classical request**. The probe described its own connection. The collector described the traffic that reached that listener. [Example deployment report (PDF, local loopback)](local-example/report/report.pdf) · [Underlying run evidence (JSON)](local-example/report/report.json)

**Which groups count as hybrid.** The client fixture, the endpoint probe and the drift check target one hybrid group, X25519MLKEM768. The collector also counts SecP256r1MLKEM768 and SecP384r1MLKEM1024 as hybrid. A server that uses one of those two groups can therefore read as classical in the probe while the collector counts its clients as hybrid. [How to read the three measurements](pytest-pqtls/TESTING.md#how-to-read-the-three-measurements)

## Try it

Scan the included orders service offline. You need Python 3.10+ and Git. The scanner reads the source without running it. On Linux or WSL2:

```sh
git clone https://github.com/PelagionRobotics/pelagion-quantum-handshake.git
cd pelagion-quantum-handshake
python3 -m venv .pqtls-0.11 && .pqtls-0.11/bin/python -m pip install ./pytest-pqtls
.pqtls-0.11/bin/pqtls-scan --no-progress ./pytest-pqtls/examples/orders
```

If `python3 -m venv` stops with "ensurepip is not available", install the venv package first. On Debian or Ubuntu that is `sudo apt install python3-venv`.

The [first-run guide](docs/first-run.md) has the Windows commands, the reviewed wheel and what the inventory should contain.

## Where it fits

**During development**, scan FastAPI, Flask, Django, or Spring source in Java and Kotlin. Inventory supported HTTPX, Requests, WebClient, RestClient and RestTemplate patterns. A service directory or environment-key mapping connects a finding to its deployed origin. Opt-in source and infrastructure cryptography inventory, SARIF and CycloneDX CBOM have been part of the toolkit since 0.10.0. [Discovery coverage](pytest-pqtls/discovery/README.md)

**During deployment**, check the TLS listener or run an application-client test. The supplied NGINX profiles can prefer or require hybrid key exchange. Scheduled checks, GitLab CI, Prometheus and Alertmanager can carry the evidence into existing operations. [Operator guides](docs/README.md#operate-a-deployment)

**During review**, read the original check verdict alongside its timestamp, negotiated group and observation point. Generate HTML and JSON reports with the core wheel. The separate opt-in showcase supplies project dashboard and provisioning configuration and uses upstream Grafana. [Visibility guide](pytest-pqtls/visibility/README.md) · [Evidence and limitations](LIMITATIONS.md)

## More in the toolkit

The five tools above answer the main questions. The toolkit also ships these, each with its own evidence scope.

| Capability | What it gives you | Evidence scope |
|---|---|---|
| [Cryptography inventory](pytest-pqtls/discovery/README.md#inventory-source-crypto) | `pqtls-scan --crypto-inventory` lists recognized hash and HMAC calls in Python, JavaScript, TypeScript, Go, Java, C, C++ and Rust source. | Source only: a finding shows a call, not that it runs. |
| [Infrastructure inventory](pytest-pqtls/discovery/README.md#inventory-infrastructure-declarations) | `pqtls-scan --infra-inventory` reads TLS policy, certificate, encryption and key declarations from Terraform and OpenTofu JSON and from CloudFormation and ARM templates. | Literal values in the listed resource types. |
| [SARIF export](pytest-pqtls/discovery/README.md#export-sarif) | `--format sarif` writes findings as SARIF 2.1.0 with stable IDs, for code scanning. | A local file. Hosted upload is not verified. |
| [CycloneDX CBOM](pytest-pqtls/discovery/README.md#export-a-cyclonedx-cbom) | A converter turns a saved report into a CycloneDX 1.6 cryptographic bill of materials. | Only what the report already established. |
| [Pull-request gate](pytest-pqtls/ci/README.md) | Compares the source findings of a baseline and a candidate checkout offline, without running the candidate's code. It ships as a GitHub composite action; a separate GitLab job template runs the deployment checks. | Automatic pull-request triggering is not verified. |
| [Protocol checks](pytest-pqtls/protocols/README.md) | `pqtls-check --protocol` covers SSH, SMTP, IMAP, POP3 and PostgreSQL. | SSH from a recorded exchange; the others against loopback peers you own. |
| [Packet captures](pytest-pqtls/discovery/PCAP.md) | An offline reader reports TLS and SSH flow evidence from a classic PCAP file. | No decryption and no live capture. |
| [MCP tools](pytest-pqtls/discovery/MCP.md) | Three local tools let a coding agent scan source, read saved evidence and probe a loopback endpoint. | Only the files and targets you list in a registry. |
| [Known-answer controls](pytest-pqtls/discovery/conformance.md) | Compares selected NIST ACVP cases for ML-KEM-768, ML-DSA-44 and SLH-DSA-SHA2-128s with a local OpenSSL 3.5.9 build. | Opt-in, with inputs you supply. It checks the algorithms in that local build. It is not a TLS observation and not a certification. |
| [Client certificates](pytest-pqtls/README.md#check-an-endpoint-that-asks-for-a-client-certificate) | `pqtls-check` and `pqtls-drift check` can present a client certificate, and the `pq_mtls_server` fixture tests a client against a server that demands one. | A refusal during the TLS handshake is reported as `refused`. A refusal at the HTTP level, as NGINX makes it, is not visible. |
| [Runner and queue](pytest-pqtls/execution/README.md) | `pqtls-run` triggers test suites, probes and drift checks with retry budgets, batches, streams and a durable queue. | HTTPS probe targets; a local worker runs queued checks. |
| [Reports](pytest-pqtls/visibility/README.md), [alerts](pytest-pqtls/monitoring/README.md) and dashboard | HTML and JSON deployment reports, Prometheus alert rules with optional Slack delivery, and a Grafana showcase. | The Grafana showcase was checked locally with synthetic data. |

## How it is tested

**Measured on 2026-12-16, on the source that version 0.11.0 is built from.** Version 0.11.1 has the same code. The released wheel has its own [release checks](verification/0.11.1.md).

- **1,935 tests in 34 files**, with more test code (15,667 lines) than toolkit source (9,988 lines). The Rust collector adds 12 unit tests, last run on 2026-12-17.
- **87.9% of lines and 81.2% of branches** of the toolkit were executed by the suite on Python 3.15.1, counting the subprocesses the tests start. That was measured on 2026-12-10 on the 0.10.1 source. It has not been measured again for 0.11.0.
- **Python 3.10 to 3.15 on every pull request.** Python 3.15 runs the hybrid TLS tests and must pass them. Python 3.10 to 3.14 run the tests that need no TLS group inspection, and one more job pairs Python 3.10 with a Python 3.15 helper. The 0.11.0 source was measured on Python 3.15.1, where 1,927 tests passed and 8 opt-in ones were skipped, and on Python 3.12.15, where 1,562 passed without a helper. On GitHub Actions it passed on all six versions on 2026-12-17.
- **Real handshakes.** The TLS tests run real handshakes on loopback, including a classical server, a TLS 1.2-only peer, a wrong hostname and an untrusted certificate.
- **Static analysis.** CodeQL scans the Python, Rust and workflow code on every pull request.

| Area | Tests |
|---|---|
| Client certificates: probe, drift check, fixture, MCP server and scan check | 498 |
| Handshake comparison and the hybrid-only offer | 294 |
| Source discovery and inventories | 406 |
| Protocol checks: SSH, SMTP, IMAP, POP3 and PostgreSQL | 124 |
| SARIF, CycloneDX CBOM, MCP tools and the pull-request gate | 123 |
| TLS measurements: fixture, endpoint probe and drift | 113 |
| Runner, retries and job queue | 133 |
| Reports that cannot be written, and unexpected errors | 94 |
| Reports, metrics and terminal output | 99 |
| Release and packaging checks | 28 |
| ACVP known-answer controls | 23 |

Continuous integration builds a test NGINX and runs the mutual TLS check, the policy profiles, the runtime drift check and the collector's live traffic check against it, and it runs the Prometheus rule tests. All of these steps passed on GitHub Actions on 2026-12-17; the validation guide records that run. It does not run the Slack delivery check or the dashboard, and nothing on Windows or macOS. The validation guide has their commands. On Windows 11 with CPython 3.15.0rc3, measured on the 0.11.0 source on 2026-12-16, 1,697 tests passed, 234 were skipped and 4 failed because of the tests' own platform assumptions. On the 0.10.1 source with CPython 3.12, 553 passed, 187 were skipped and 3 failed. [What the suite contains](pytest-pqtls/TESTING.md#what-the-suite-contains) · [Continuous integration](pytest-pqtls/TESTING.md#continuous-integration) · [Validation status](LIMITATIONS.md#validation-status)

**Python versions.** PQ-TLS installs on Python 3.10 or later, and offline scanning with `pqtls-scan` works on all of them. Measuring a negotiated key-exchange group needs Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. With an older application interpreter, the pytest fixture can start its TLS helper on a separate Python 3.15. [Runtimes without hybrid TLS support](pytest-pqtls/TESTING.md#runtimes-without-hybrid-tls-support)

## Documentation

| Read this | When you want to understand |
|---|---|
| [Project philosophy](docs/philosophy.md) | Why the toolkit keeps source findings, handshake results and live traffic distinct. |
| [Architecture and data flow](docs/architecture.md) | How evidence moves from a source declaration to a verified handshake, and into dashboards, alerts and reports. |
| [Repository map](docs/repository.md) | Where to change a scanner, test a CLI, update a dashboard or edit documentation. |
| [First run](docs/first-run.md) | How to produce and inspect a real inventory from the included service example. |
| [Cloud examples archive](examples/cloud/README.md) | Earlier AWS, Google Cloud and Azure templates, an offline validator and labeled loopback reports. Live cloud validation is deferred. |
| [Roadmap](ROADMAP.md) | What ships today and what would qualify the project for a small-team pilot. |
| [Changelog](CHANGELOG.md) | What changed for users in each release. |
| [Limitations](LIMITATIONS.md) | What each result proves, coverage boundaries, the state of the reliability review and environments already tested. |
| [Accessibility](ACCESSIBILITY.md) | How to read results as text, turn off motion and color, and report a barrier. |
| [Contributing](CONTRIBUTING.md) | How to make a focused change and verify it through the installed entry point. |

The toolkit is available as a Python wheel alongside a separate Rust collector. The 0.11.0 wheel was verified in Linux/WSL2, including hybrid loopback TLS and a real NGINX, and with an offline scan on Windows. The 0.11.1 wheel holds the same Python modules, byte for byte. Its own checks did not repeat the hybrid TLS and NGINX runs. The project is MIT-licensed. The reviewed dependency artifacts have their own terms and notices. [0.11.1 release checks](verification/0.11.1.md) · [0.11.0 release checks](verification/0.11.0.md) · [0.10.0 release inventory](docs/milestones/m02f2dc0b/release-inventory.md) · [Earlier 0.9.1 checks](verification/0.9.1.md) · [Coding-agent workflows](AGENTS.md)

## Read it in your language

The 0.8.0 field guide, technical review and toolkit guide come in 15 languages, each in Markdown and PDF. The current documentation is in English.

<table class="pq-readme-langs" markdown="1">
<tr markdown="1">
<td markdown="1">

[<img src="docs/assets/flags/en.svg" width="20" height="15" alt="">&nbsp;English](editions/en/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/ar.svg" width="20" height="15" alt="">&nbsp;<span lang="ar" dir="rtl">العربية</span>](editions/ar/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/de.svg" width="20" height="15" alt="">&nbsp;<span lang="de">Deutsch</span>](editions/de/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/es.svg" width="20" height="15" alt="">&nbsp;<span lang="es">Español</span>](editions/es/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/fa.svg" width="20" height="15" alt="">&nbsp;<span lang="fa" dir="rtl">فارسی</span>](editions/fa/paper/hybrid-tls-field-guide.md)

</td>
</tr>
<tr markdown="1">
<td markdown="1">

[<img src="docs/assets/flags/fr.svg" width="20" height="15" alt="">&nbsp;<span lang="fr">Français</span>](editions/fr/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/hi.svg" width="20" height="15" alt="">&nbsp;<span lang="hi">हिन्दी</span>](editions/hi/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/ja.svg" width="20" height="15" alt="">&nbsp;<span lang="ja">日本語</span>](editions/ja/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/ko.svg" width="20" height="15" alt="">&nbsp;<span lang="ko">한국어</span>](editions/ko/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/nl.svg" width="20" height="15" alt="">&nbsp;<span lang="nl">Nederlands</span>](editions/nl/paper/hybrid-tls-field-guide.md)

</td>
</tr>
<tr markdown="1">
<td markdown="1">

[<img src="docs/assets/flags/pt-BR.svg" width="20" height="15" alt="">&nbsp;<span lang="pt-BR">Português do Brasil</span>](editions/pt-BR/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/ru.svg" width="20" height="15" alt="">&nbsp;<span lang="ru">Русский</span>](editions/ru/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/tr.svg" width="20" height="15" alt="">&nbsp;<span lang="tr">Türkçe</span>](editions/tr/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/uk.svg" width="20" height="15" alt="">&nbsp;<span lang="uk">Українська</span>](editions/uk/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/zh-Hans.svg" width="20" height="15" alt="">&nbsp;<span lang="zh-Hans">简体中文</span>](editions/zh-Hans/paper/hybrid-tls-field-guide.md)

</td>
</tr>
</table>

[All editions, reviews and PDFs](editions/README.md)

## Support the project

PQ-TLS is an independent project, built and maintained by one developer. If it helped you check a migration, a star is the simplest way to say so. It is also how other teams find the project.

<div align="center" markdown="1">

[<img src="docs/assets/buttons/star-on-github.svg" height="36" alt="Star PQ-TLS on GitHub">](https://github.com/PelagionRobotics/pelagion-quantum-handshake) [<img src="docs/assets/buttons/watch-releases.svg" height="36" alt="Watch PQ-TLS releases">](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases) [<img src="docs/assets/buttons/follow-pelagion.svg" height="36" alt="Follow Pelagion on GitHub">](https://github.com/PelagionRobotics)

</div>

To hear about a new version, choose **Watch**, then **Custom**, then **Releases** at the top of the repository page. Tried PQ-TLS on your own service? [Tell us what you found](https://github.com/PelagionRobotics/pelagion-quantum-handshake/issues/new/choose): reports from real deployments decide what comes next on the [roadmap](ROADMAP.md). More from Pelagion at [pelagionrobotics.com](https://pelagionrobotics.com).

## Author

PQ-TLS is created and maintained by Hirad Emamialagha. To cite the project, use the [citation file](CITATION.cff). [How to contribute](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Report a security issue](SECURITY.md)

---

<div align="center" markdown="1">

<img src="docs/assets/pqtls-mark.svg" width="32" height="32" alt="">

PQ-TLS · [MIT license](LICENSE) · [Back to top](#pq-tls)

</div>
