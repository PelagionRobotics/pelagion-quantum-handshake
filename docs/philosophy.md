# Project philosophy

PQ-TLS exists because a team can enable hybrid TLS, see one successful probe, and still have clients negotiating classical key exchange. The toolkit records the evidence needed to explain that outcome to a developer, an operator, or a release reviewer.

### Identify the observer

Every result should let the reader name the observer and the connection it saw. A fixture records the application client under test. An endpoint probe records the probe’s own handshake. A collector counts logged requests at one NGINX terminator. Requests on the same connection can contribute several records. A CDN in front of an origin adds a separate TLS leg.

![Diagram: on one deployment, pqtls-check sees only its own handshake, pqtls-collector sees every request the NGINX terminator logs, including a classical client, and the pq_tls_server fixture sees the client under test in a test run.](assets/diagrams/observers.svg)

### Let the source suggest where to measure

Static discovery finds declarations and client calls without executing the application. The operator supplies deployment origins, because a checkout may serve multiple environments. Keep the original file and line attached to the measured origin. Thirty routes through one configured listener can share the same probe result.

### Keep uncertainty visible

A classical negotiation is evidence. A failed certificate check, an unknown destination, or a stale snapshot leaves a question open. Preserve the reason, the original verdict, and any successful measurements alongside it. Never synthesize a positive result from a missing observation.

### Make the first action small and reversible

A developer should be able to inspect a local repository before setting up monitoring, providing production access, or changing server policy. Policy changes, new ingress mappings, and live deployment checks are explicit actions. stdout carries structured output. Interactive feedback belongs on stderr.

### Test the claim where someone will use it

A unit test can verify path matching. A loopback listener can verify negotiation. Testing the installed wheel catches packaging and CLI failures. A real team on a clean machine is needed to validate onboarding. Our [limitations](../LIMITATIONS.md) and [roadmap](../ROADMAP.md) describe where the evidence currently ends.
