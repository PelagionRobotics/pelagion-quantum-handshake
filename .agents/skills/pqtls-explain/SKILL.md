---
name: pqtls-explain
description: Explain PQ-TLS components, read deployment evidence, or help a team decide what a hybrid TLS result proves.
---

# Interpret a PQ-TLS result

Start at the repository root, the directory containing `pytest-pqtls/` and `editions/`. Open `README.md` to choose the reader's language. Use `pytest-pqtls/TESTING.md` for the precise meaning of a measurement.

Match the user's question to the observation:

| Question | Evidence to read | What a positive result establishes |
|---|---|---|
| Did my application client use hybrid TLS? | `pq_tls_server` fixture output | Completed test requests used the observed group on connections to the fixture. |
| What does this endpoint negotiate? | `pqtls-check` JSON and process exit | This client offer and network path negotiated the reported group with the certificate-verified terminator. |
| Can a classical-only client still connect? | Runtime checks described in `pytest-pqtls/nginx/DRIFT.md` | Read the classical-only control alongside the hybrid control and the configured enforcement policy. A hybrid success alone leaves this question open. |
| What did users actually use? | Rust collector metrics from the observed NGINX TLS terminator | Counts represent HTTPS requests. Session reuse can put multiple requests on one connection. |
| Is the evidence current? | Report timestamps, original check exits, service and environment labels | Compare capture time and source against the deployment being discussed. Surface missing, stale or inconclusive evidence. |

For a worked example, open `local-example/report/report.json` and its sibling PDF. Identify the service, environment, capture time, and which sections support the answer. Describe these as historical loopback measurements. For the current test scope, consult `verification/0.10.1.md`, `docs/milestones/m02f2dc0b/test-evidence.md` and `LIMITATIONS.md`. The original review findings are in `editions/en/review/technical-review.md`, and `LIMITATIONS.md` says which of them version 0.10.0 closes. Finish with the result, the network leg it covers, and anything the available evidence leaves open.
