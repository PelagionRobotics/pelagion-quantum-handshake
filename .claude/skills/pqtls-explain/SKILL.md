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
| Did the TLS terminator change between two runs? | `handshake_drift` in `pqtls-check` JSON, described under "Compare two runs" in `pytest-pqtls/monitoring/README.md` | `server_changed`: with the same probe, the server side of the handshake differs from the run written earlier. It does not say which component changed. `none` means the probe saw the same handshake twice, not that nothing changed. `client_changed`, `incomplete` and `not_comparable` are not findings about the server. |
| The result is classical. Would this endpoint take the hybrid group at all? | `hybrid_only` in `pqtls-check` JSON, written with `--offer-hybrid-only` and described under "After a classical result: offer the hybrid group alone" in `pytest-pqtls/monitoring/README.md` | `accepted`: a second handshake that offered only X25519MLKEM768 completed, so something at this address has the group. It does not show which terminator chose the classical group in the first handshake, or why. `rejected`: the terminator that answered the second connection refused that offer with a handshake failure alert. Behind a load balancer that can be another terminator than the one that answered first. `unknown` is not a finding. The result, the exit code and the metrics stay those of the first handshake. |
| What did a recorded SSH key exchange select? | `kex` in the JSON of `pqtls-check --protocol ssh`, described in `pytest-pqtls/protocols/README.md` | `selected_class` labels the selected key exchange name of one recording as `hybrid`, `post_quantum`, `classical` or `unknown`. It reads a recording that was supplied. It does not connect to a server, and it says nothing about other connections. When both sides offer a hybrid name and the selection is classical, the labels do not say why. |
| Can a classical-only client still connect? | Runtime checks described in `pytest-pqtls/nginx/DRIFT.md` | Read the classical-only control alongside the hybrid control and the configured enforcement policy. A hybrid success alone leaves this question open. |
| What did users actually use? | Rust collector metrics from the observed NGINX TLS terminator | Counts represent HTTPS requests. Keep-alive can put many requests on one connection. With the `pqtls2` log format, requests on resumed TLS sessions are counted separately. |
| Is the evidence current? | Report timestamps, original check exits, service and environment labels | Compare capture time and source against the deployment being discussed. Surface missing, stale or inconclusive evidence. |

For a worked example, open `local-example/report/report.json` and its sibling PDF. Identify the service, environment, capture time, and which sections support the answer. Describe these as historical loopback measurements. For the current test scope, consult `verification/0.11.1.md`, `verification/0.11.0.md`, `docs/milestones/m02f2dc0b/test-evidence.md` and `LIMITATIONS.md`. The original review findings are in `editions/en/review/technical-review.md`, and `LIMITATIONS.md` says which of them version 0.10.0 closes. Finish with the result, the network leg it covers, and anything the available evidence leaves open.
