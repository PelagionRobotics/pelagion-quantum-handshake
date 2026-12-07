<h1><img src="docs/assets/pqtls-banner.png" alt="PQ-TLS · Hybrid TLS verification"></h1>

PQ-TLS helps a service team answer three questions during a migration to hybrid TLS. Which connections does our code depend on? What key exchange did our deployed endpoint negotiate? What did the clients reaching NGINX actually use?

**Version 0.10.0** · [Try the offline scan](docs/first-run.md) · [Test evidence](docs/milestones/m02f2dc0b/test-evidence.md) · [Release inventory and checksums](docs/milestones/m02f2dc0b/release-inventory.md#phase-2-verified-replacement-candidate)

[Documentation](docs/README.md) · [First run](docs/first-run.md) · [Accessibility](ACCESSIBILITY.md) · [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

**Read the field guide in your language.** The 0.8.0 field guide, technical review and toolkit guide come in 13 languages, each in Markdown and PDF. The current documentation is in English.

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

[<img src="docs/assets/flags/fr.svg" width="20" height="15" alt="">&nbsp;<span lang="fr">Français</span>](editions/fr/paper/hybrid-tls-field-guide.md)

</td>
</tr>
<tr markdown="1">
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
<td markdown="1">

[<img src="docs/assets/flags/pt-BR.svg" width="20" height="15" alt="">&nbsp;<span lang="pt-BR">Português do Brasil</span>](editions/pt-BR/paper/hybrid-tls-field-guide.md)

</td>
</tr>
<tr markdown="1">
<td markdown="1">

[<img src="docs/assets/flags/ru.svg" width="20" height="15" alt="">&nbsp;<span lang="ru">Русский</span>](editions/ru/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/uk.svg" width="20" height="15" alt="">&nbsp;<span lang="uk">Українська</span>](editions/uk/paper/hybrid-tls-field-guide.md)

</td>
<td markdown="1">

[<img src="docs/assets/flags/zh-Hans.svg" width="20" height="15" alt="">&nbsp;<span lang="zh-Hans">简体中文</span>](editions/zh-Hans/paper/hybrid-tls-field-guide.md)

</td>
<td></td>
<td></td>
</tr>
</table>

[All editions, reviews and PDFs](editions/README.md)

## What a result tells you

In the archived loopback example, the endpoint probe negotiated **X25519MLKEM768**. The NGINX collector observed **two hybrid requests and one classical request**. The probe described its own connection. The collector described the traffic that reached that listener. [Example deployment report (PDF, local loopback)](local-example/report/report.pdf) · [Underlying run evidence (JSON)](local-example/report/report.json)

| Question | Use | Evidence you get |
|---|---|---|
| Where does this service use HTTP? | `pqtls-scan` | Recognized routes and outbound clients, with source files and line numbers. |
| Which of those deployments negotiate hybrid TLS? | `pqtls-scan-check` | Source findings linked to verified handshake results for configured origins. Unresolved destinations stay visible. |
| What does our application client negotiate? | `pq_tls_server` | The negotiated group on connections exercised by your pytest integration test. |
| Has our deployed policy changed? | `pqtls-check` and `pqtls-drift` | A verified endpoint handshake, plus independent checks of NGINX configuration and running behavior. |
| What are clients using over time? | `pqtls-collector` | Prometheus request counts from the NGINX TLS terminator, visualized in Grafana. |

## Where it fits

**During development**, scan FastAPI, Flask, Django, or Spring source in Java and Kotlin. Inventory supported HTTPX, Requests, WebClient, RestClient and RestTemplate patterns. A service directory or environment-key mapping connects a finding to its deployed origin. Version 0.10.0 adds opt-in source and infrastructure cryptography inventory, SARIF and CycloneDX CBOM. [Discovery coverage](pytest-pqtls/discovery/README.md)

**During deployment**, check the TLS listener or run an application-client test. The supplied NGINX profiles can prefer or require hybrid key exchange. Scheduled checks, GitLab CI, Prometheus and Alertmanager can carry the evidence into existing operations. [Operator guides](docs/README.md#operate-a-deployment)

**During review**, read the original check verdict alongside its timestamp, negotiated group and observation point. Generate HTML and JSON reports with the core wheel. The separate opt-in showcase supplies project dashboard and provisioning configuration and uses upstream Grafana. [Visibility guide](pytest-pqtls/visibility/README.md) · [Evidence and limitations](LIMITATIONS.md)

## Inside the project

| Read this | When you want to understand |
|---|---|
| [Project philosophy](docs/philosophy.md) | Why the toolkit keeps source findings, handshake results and live traffic distinct. |
| [Repository map](docs/repository.md) | Where to change a scanner, test a CLI, update a dashboard or edit documentation. |
| [First run](docs/first-run.md) | How to produce and inspect a real inventory from the included service example. |
| [Cloud examples archive](examples/cloud/README.md) | Earlier AWS, Google Cloud and Azure templates, an offline validator and labeled loopback reports. Live cloud validation is deferred. |
| [Roadmap](ROADMAP.md) | What ships today and what would qualify the project for a small-team pilot. |
| [Limitations](LIMITATIONS.md) | Coverage boundaries, unresolved review findings and environments already tested. |
| [Contributing](CONTRIBUTING.md) | How to make a focused change and verify it through the installed entry point. |

The toolkit is available as a Python wheel alongside a separate Rust collector. The 0.10.0 wheel was verified in Linux/WSL2, including hybrid loopback TLS, and in Windows offline checks. The project is MIT-licensed. The reviewed dependency artifacts have their own terms and notices. [Release inventory](docs/milestones/m02f2dc0b/release-inventory.md) · [Earlier 0.9.1 checks](verification/0.9.1.md) · [Language editions](editions/README.md) · [Coding-agent workflows](AGENTS.md)

## Author

PQ-TLS is created and maintained by Hirad Emamialagha. To cite the project, use the [citation file](CITATION.cff). [How to contribute](CONTRIBUTING.md) · [Report a security issue](SECURITY.md)
