# Limitations

## What each success proves

| Result | Scope of the evidence | What still needs separate evidence |
|---|---|---|
| Source finding | A supported pattern exists in the scanned checkout. Paths are local declaration fragments. | Runtime registration, full mounted paths, service ownership and whether the code is active in a deployment. |
| Hybrid endpoint probe | A certificate-verified TLS 1.3 handshake with the configured origin selected X25519MLKEM768 from the probe’s offer. | The actual application client, every address behind a load balancer, other TLS legs, HTTP behavior and certificate signature algorithms. |
| Passing client fixture | The exercised application requests met the fixture’s hybrid assertion. | Production traffic and protocols beyond the fixture’s HTTP/1.x GET and fixed-length POST support. |
| Matching drift result | The sampled disk fingerprint and handshake behaviors matched the approved baseline and policy. | Full client compatibility, all resumption scenarios and all possible server configurations. |
| Collector counts | Request-bearing NGINX access-log records at the observed terminator. | Unique handshakes, rejected pre-HTTP handshakes, other terminators and traffic missed during downtime. |

**Discovery coverage.** The scanner understands selected FastAPI, Flask, Django, Java/Kotlin Spring, Requests, HTTPX and Spring client patterns. Generated routes, custom wrappers and Spring functional routers can be missed. Source-only origins require explicit deployment configuration for probing. A green enforcement exit applies to the recognized, mapped inventory in that run. [Full adapter table](pytest-pqtls/discovery/README.md)

**Runtime and output.** Offline scanning supports Python 3.10+. Group-aware probing needs a capable Python/OpenSSL combination. The separate collector is built from source with Rust; its tests and live check ran on Linux x86-64. The visibility Compose example assumes Linux host networking. The combined command defaults to JSON and can export SARIF. Direct ingestion of combined discovery records into the dashboard or deployment report remains open.

## Reliability review

Version 0.10.0 closes the five earlier reliability findings within the tested scope. Staging and hosted CI adoption require separate evidence. [Reviewer test evidence](docs/milestones/m02f2dc0b/test-evidence.md) · [Original review](editions/en/review/technical-review.md) · [Roadmap](ROADMAP.md)

## Validation status

- **Installed wheel.** The installed 0.10.1 wheel passed 737 tests in WSL on Python 3.15.1, with six skips for opt-in vectors, and its policy and drift checks passed against a real NGINX. Windows verification covers offline scans. [0.10.1 release checks](verification/0.10.1.md) · [0.10.0 wheel and profile verification](docs/milestones/m02f2dc0b/todo.md#p2-t09-replacement-candidate-verified)
- **Current source.** Measured on 2026-12-10, on the source that 0.10.1 is built from: the tree has 743 tests, and the CI workflow runs them on Python 3.10 to 3.15 for every pull request. On Python 3.15.1 they execute 87.9% of the toolkit's lines and 81.2% of its branches. CI does not run the NGINX, Prometheus, Alertmanager or dashboard checks. [What the suite contains](pytest-pqtls/TESTING.md#what-the-suite-contains)
- **CI.** The GitLab template ran against local loopback. Earlier private GitHub sandbox checks covered trusted dispatch and downloadable SARIF fallback. Automatic PR triggering and code-scanning upload remain unverified. [Reviewer test evidence](docs/milestones/m02f2dc0b/test-evidence.md)
- **Dashboard.** The separate Grafana showcase was checked locally in a browser with synthetic data, including keyboard navigation and the accessibility tree. Spoken screen-reader output remains unverified. [Browser evidence and limits](docs/milestones/m02f2dc0b/todo.md#p2-t05-live-showcase-checkpoint)
- **Cloud.** Live provider provisioning and handshake checks are deferred. The earlier cloud archive records offline template checks and loopback measurements. [Archived cloud verification](examples/cloud/VERIFICATION.md)
- **Documentation.** The current repository guides are in English. The 15 language editions reflect the 0.8.0 documentation and automated editorial review. The 0.9.1 release established the project’s MIT license. [Project license](LICENSE)
