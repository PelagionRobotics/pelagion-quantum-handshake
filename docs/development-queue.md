# Development queue

## Verified · reliability

Version 0.10.0 closes H1–H5 within the tested scope. The original findings and acceptance criteria remain below. [Historical H1–H5 review](../editions/en/review/technical-review.md#high-priority-findings) · [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md)

| Order | Finding and original owner role | Acceptance criteria |
|---|---|---|
| 1 | H1 · Interrupted probe verdict. Runner maintainer. | Inline and queued jobs retain the original child status and TLS observation. Interruption or incomplete required publication produces a structured operational error and cannot pass enforcement. |
| 2 | H3 · Lost parallel pytest worker. Fixture maintainer. | An incomplete observation or lost worker produces an inconclusive result and cannot publish a fresh all-hybrid snapshot. An ordinary failure with complete TLS observations remains distinguishable. |
| 3 | H2 · Fixture timing during handshake failures. Fixture maintainer. | After a rejected handshake, an immediate assertion observes the failure using a consistent helper snapshot. The regression avoids additional requests and timing sleeps. |
| 4 | H4 · Metrics output paths. Drift maintainer. | Reject destinations that alias protected inputs, including NGINX includes. Assert that existing input bytes survive and that a valid metrics directory still works. |
| 5 | H5 · Helper cleanup after deadlines. Runner and fixture maintainers. | After a deadline, verify that the helper process, open port and temporary credential material are gone on the supported platforms. |

## Next · pilot and operations

| Work | Proposed owner | Acceptance evidence |
|---|---|---|
| Hosted CI adoption | CI maintainer | Exercise automatic GitHub PR triggering and code-scanning upload in an authorized repository. Record the review location, gate, upload and downloadable SARIF fallback. |
| Spoken dashboard navigation | Visibility maintainer and accessibility reviewer | Record screen-reader announcements and barriers for the key filters and the missing-evidence panel. The browser, keyboard and accessibility-tree check is complete. [Showcase results](milestones/m02f2dc0b/todo.md#p2-t05-live-showcase-checkpoint) |
| Deferred · live provider staging | Platform operator | Choose a provider and record the service owner, authorized account, budget and cleanup plan before provisioning. Capture provider and trust evidence from the owned staging endpoint. |
| Resumed request in the collector's live scenario | Collector maintainer | The live check of collector 0.9.0 ran on 2026-12-09 against NGINX 1.30.8 built with OpenSSL 3.5.10, and both `promtool` rule suites passed. A one-off script sent a request on a resumed session, on TLS 1.3 with the unbuffered log mode: NGINX wrote `r` for it and the collector counted it under `session="resumed"`. Since 2026-12-14 `collector/tests/smoke.py --nginx` sends two requests on a resumed X25519MLKEM768 session itself and fails unless the client reports both as reused. It passed that day in both log modes, against NGINX 1.30.8 built with OpenSSL 3.5.9. What is left: it sends no request on a resumed X25519 session. Add one to the live scenario, so that every live run checks the flag for both classes. |
| Handshake comparison field check | Probe maintainer | Write a handshake file against an owned staging terminator. Change its TLS settings or replace it, and record what the comparison reports. Repeat with no change, a day apart, to see how often an unchanged address differs between runs. Record the runtime, network path and time. [Compare two runs](../pytest-pqtls/monitoring/README.md#compare-two-runs) |
| Hybrid-only offer field check | Probe maintainer | Run `pqtls-check --offer-hybrid-only` against an owned staging terminator that supports X25519MLKEM768 and prefers a classical group, and against one that does not support it. Record the outcome, the terminator and its TLS library, the runtime and the network path. An accepted offer has been seen on a loopback OpenSSL server only. [Offer the hybrid group alone](../pytest-pqtls/monitoring/README.md#after-a-classical-result-offer-the-hybrid-group-alone) |
| Release the work after 0.10.1 | Release engineering | Give client certificates, the handshake comparison, the hybrid-only offer, the SSH key exchange labels and collector 0.9.0 a toolkit version. Rebuild the wheel from this source and test its entry points. |
| Triage native Windows suite differences | Runtime and fixture maintainers | Recheck the locked helper log, pipe polling and loopback retry and refusal behavior on a group-aware Windows runtime. Compare with the [passing WSL2 baseline](local-setup.md#runtime-and-results). |
| New distribution scope | Release engineering | Review the exact files, dependency terms, provenance and notices for any later source export, container or bundled runtime. [0.10.0 release inventory](milestones/m02f2dc0b/release-inventory.md) |

## Later · coverage and specialist workflows

| Work | Proposed owner | Acceptance evidence |
|---|---|---|
| Broader source and infrastructure coverage | Discovery and infrastructure maintainers | Derive fixtures from representative repositories. Record recognized, unrelated and unresolved cases and link additional supported assets to CBOM. |
| Deferred · cloud demo migration | Cloud examples maintainer | Use the [completed comparison](test-debt-backlog.md) as historical evidence. Scope a future change to the demo pin or provider integration separately. |

Version 0.10.0 implements REQ-01 through REQ-09 within their documented boundaries. REQ-02's hosted checks are the open CI adoption item above. [Capability requirements](capability-requirements.md) · [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md)
