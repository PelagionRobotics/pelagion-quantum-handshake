# Architecture and data flow

[![PQ-TLS architecture. Four groups of parts: source discovery, TLS verification, operations and evidence outputs. Outside the repository: the NGINX terminator, Prometheus and Grafana.](assets/pqtls-architecture.png)](assets/pqtls-architecture.png)

The diagram shows who runs which part and where its evidence goes. A blue box is a command the service team runs. A dashed box is a system outside this repository. Each box names the file that holds the part. Select the image for full size, or open the [scalable version](assets/pqtls-architecture.svg).

## Watch the explainer

[![Open the PQ-TLS explainer video, 85 seconds](assets/pqtls-explainer-thumbnail.jpg)](https://github.com/PelagionRobotics/pelagion-media-assets/blob/main/pqtls/video/pqtls-explained-landscape.mp4)

The video walks through the source scan, the client test, the endpoint probe, the drift check and the live traffic counts. Its captions are on screen. The file is kept in the [media assets repository](https://github.com/PelagionRobotics/pelagion-media-assets). Select the image to open the file there, then select **View raw** to download it and play it. For a phone there is a [portrait version](https://github.com/PelagionRobotics/pelagion-media-assets/blob/main/pqtls/video/pqtls-explained-portrait.mp4), which runs 75 seconds.

## From a declaration to a verified handshake

![Diagram: pqtls-scan-check scans the orders service, maps two routes to the orders origin and the billing call to the billing origin, probes each origin once and writes one JSON report whose exit code can gate CI. A finding with no mapping stays unresolved and keeps its reason.](assets/diagrams/scan-check-flow.svg)

1. The scanner walks the selected repository or service directory. Python syntax trees and a Java/Kotlin source recognizer produce findings with file, line, declaration and any recognized literal origin or environment-key name.
2. The connector reads a deployment configuration. It matches inbound declarations to origin mappings by source directory. Supported outbound calls match an explicitly configured origin or an environment-key binding.
3. For each distinct matched HTTPS hostname and port, the connector calls the endpoint probe. The probe checks the certificate and reads the negotiated TLS group. Multiple findings may reference the same check. An unmatched finding keeps its reason.
4. The connector writes one JSON report containing both the findings and a map of endpoint results. CI may enforce hybrid negotiation with its exit code. The optional scan animation and summaries use stderr.

For example, consider two routes in an orders service and one outbound billing call. If both routes map to the orders origin and billing has its own origin, the combined command makes two endpoint checks by default. If billing’s origin is unknown, the orders handshake can still complete, while the billing row remains unresolved.

## Other evidence paths

![Diagram: the fixture, probe and drift check write metric snapshots that reach Prometheus through a textfile collector or Pushgateway, Prometheus scrapes the collector directly and feeds Grafana and Alertmanager, which can notify Slack, and pqtls-report turns the evidence files into an HTML and JSON report.](assets/diagrams/evidence-pipeline.svg)

| Producer | Observation | Consumer |
|---|---|---|
| Pytest fixture | Groups on the application-client connections exercised by the tests | Test assertion, optional metrics snapshot and deployment report |
| Standalone endpoint probe | Group on a fresh handshake to one origin. In the source tree after 0.10.1 it can also write that handshake to a file and report whether a later run differs from it. After a classical result it can offer the hybrid group alone and report whether the endpoint accepts that. | JSON, optional Prometheus snapshot, CI gate and deployment report. The comparison adds a handshake file and its own exit code. [Compare two runs](../pytest-pqtls/monitoring/README.md#compare-two-runs). The hybrid-only offer adds `hybrid_only` to the JSON and changes no exit code. [After a classical result](../pytest-pqtls/monitoring/README.md#after-a-classical-result-offer-the-hybrid-group-alone) |
| NGINX drift checker | Configuration fingerprint and fresh runtime negotiation behavior | JSON, optional metrics, alerts and deployment report |
| Rust collector | Logged request counts by negotiated-group class at the terminator. Collector 0.9.0, built from the source tree, also counts requests on fresh and on resumed sessions apart. | Prometheus, Grafana, alerts and captured report input. The shipped dashboard and alert rules read the combined count. [Fresh and resumed sessions](../pytest-pqtls/collector/README.md#fresh-and-resumed-sessions) |
| Repository scanner or combined command | Source inventory, mappings and optional endpoint outcomes | JSON for developers and CI |

The event runner supports registered fixture, probe and drift targets, with optional SQLite-backed delivery. Run discovery as its own command or CI step. [Execution guide](../pytest-pqtls/execution/README.md)

## Working across a TLS boundary

![Diagram: with an edge provider in front, a probe of the public hostname observes TLS leg 1 from the client to the edge, while a collector at the origin observes requests arriving over TLS leg 2.](assets/diagrams/tls-legs.svg)

If an edge provider terminates public TLS, probing its public hostname samples the client-to-edge leg. An origin-side NGINX collector observes traffic arriving at the origin. Record the deployment, hostname, observation point and time before comparing results. [Read the evidence limits](../LIMITATIONS.md)
