# Adversarial review of pytest-pqtls 0.7.0

**4 December 2026 · Reviewed product and release decision**

The toolkit can distinguish its preferred and required NGINX profiles in controlled tests and observe hybrid key exchange on real requests. It is suitable for a supervised staging pilot. **Defer using its runner exit code or fixture metrics as the sole production release gate.** Both can give a successful signal after part of the measurement failed. Five findings below have high impact under their stated conditions. The higher-priority remedies concern evidence handling and process supervision. No change to a cryptographic primitive is proposed.

The package in this delivery is the exact reviewed release. Its SHA-256 is `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`. References such as `jobs.py:85` refer to `src/pytest_pqtls/` in that archive unless a different directory is shown. All listed remedies are proposed changes.

## How the review was conducted

Four fresh GPT-6.2 Sol agents, each at extra-high reasoning, received separate assignments. One technical reviewer inspected TLS, fixtures, collector and evidence. A second inspected retries, queue and runner lifecycle, Prometheus, CI and packaging. Two research reviewers independently compared the product with official standards and implementation guidance. One focused on IETF, IANA and NIST, the other on NGINX, OpenSSL and operator procedures. The lead checked release paths, source documents, the archive digest and selected observations, reran the shipped suites, and repeated the manual handshake matrix. This is an internal software review with reproducible local observations.

**Priority convention.** High indicates a false success, unsafe file replacement or an uncontained process with a meaningful operational consequence. Medium indicates evidence loss, misleading diagnostics or an operational failure under a narrower condition. Low indicates a bounded validation or status-reporting defect. These priorities describe deployment impact, rather than formal vulnerability scores.

## High-priority findings

### H1. An interrupted probe can pass the deployment gate

**Observed.** A verified handshake completed. The probe emitted its result and then received SIGTERM before writing its metrics snapshot. The child status was −15 on Linux, the snapshot was missing, and `pqtls-run trigger` returned 0. The lead independently observed the same outcome. The negotiated group in the JSON was genuine. The overall job success was incorrect. Queued drains use the same exit aggregation. The reproduced case used the inline trigger. See `jobs.py:111–125` and `runner.py:56, 79–83`.

**Operator action.** For a required check, validate the job-level and child outcome, the expected fresh artifact and its identity before promotion. Reject a signal or missing required publication. **Repair criterion.** Normalize unexpected exits/signals to a structured operational error with exit 2, preserve the original child status and TLS evidence, and assert this behavior for both inline and queued jobs.

### H2. The fixture can assert success while a failed handshake is still being recorded

**Observed.** A fixture first received one verified hybrid request. A later TLS 1.2 attempt was rejected. An immediate assertion could read the earlier snapshot before the helper had written the error. The technical reviewer saw 19 false passes in 30 iterations. The lead saw 22 in another 30. These counts establish a scheduling race and should not be extrapolated to production frequency. Two existing tests insert another successful request before the assertion, which synchronizes with the sequential helper. See `_server.py:36–46`, `plugin.py:86–110`, and `tests/test_fixture.py:52, 131`.

**Operator action.** For tests that intentionally cause rejection, assert the rejected client's outcome directly and keep that evidence. **Repair criterion.** Give the helper an explicit barrier for all started operations, then return a consistent snapshot. Exercise an immediate assertion after a rejection, with no extra request or arbitrary sleep.

### H3. A lost xdist worker can produce a fresh, fully hybrid fixture snapshot

**Observed.** One worker reported a good fixture observation. A fixture-bearing test then lost its worker. Pytest reported a failure, while the saved metrics showed hybrid 1, classical 0 and inconclusive 0. The shipped Prometheus rule accepts that combination as verified hybrid. The controller collects teardown reports and accepts exit 1 if it received any counts. See `plugin.py:59–72` and `monitoring/pqtls.rules.yml:9–16`.

**Operator action.** Treat a worker-loss report as incomplete evidence even if the TLS snapshot is fresh. Require the original pytest result alongside the metrics. **Repair criterion.** Track incomplete fixture observations and worker loss explicitly. A crash must cause inconclusive evidence, while an unrelated ordinary test failure with complete TLS observations should remain distinguishable.

### H4. A metrics destination can overwrite an included NGINX policy

**Observed.** With write permission, a drift check whose metrics destination pointed to a temporary active policy include returned 0 and replaced that include with Prometheus text. The next NGINX configuration test failed. The checker guards the main config and baseline paths, but its final atomic replace can still target an included file. See `drift.py:199–205, 224–229` and `metrics.py:63`.

**Operator action.** Give the checker read-only access to the config, baseline and trust inputs. Grant write access only to a separate metrics directory. **Repair criterion.** Restrict or validate destinations before the measurement, including config includes and explicit inputs. Add a test that verifies original bytes survive a rejected destination and that a valid metrics directory still works.

### H5. A fixture deadline can leave the TLS helper alive

**Observed.** A real fixture exceeded a managed two-second deadline. The runner reported `job_deadline`, but the helper still accepted local connections. Deadline handling terminates the direct pytest process. The helper's cleanup normally runs inside pytest. Repetition can leave listeners, processes and temporary material behind. See `jobs.py:84–88`, `plugin.py:136, 157–164` and `_server.py:98`.

**Operator action.** Run each managed fixture job in a process scope or container with a bounded lifetime and clean up the whole scope on termination. **Repair criterion.** Supervise descendants on supported platforms, reap them after timeout, and verify that the helper process, open port and temporary credentials are gone.

## Additional findings

| Priority and location | Evidence and consequence | Repair and regression criterion |
|---|---|---|
| Medium, potentially high for unattended monitoring · `collector/src/follow.rs:22–30, 110–122` | During rotation, a replacement FIFO blocked the log open before the regular-file check. After a regular file returned, two new records remained uncounted and source health stayed 1. | Use a nonblocking open, verify the opened file type and track last successful poll age. Test healthy file → FIFO → healthy file across multiple polls. Monitor independent log freshness until corrected. |
| Medium · `jobs.py:85–86`, `runner.py:79–80` | A completed test emitted one non-UTF-8 byte. The worker's strict decoding failed before saving its result. The job remained running and recovery could repeat its effects. | Capture bytes with a defined decoding policy and persist a terminal per-job error where appropriate. A binary-writing test and its queued successor should complete once. |
| Medium · `runner.py:34–37`, `jobqueue.py:70–74` | A retained event replayed after its route was removed returned an unconfigured-type error instead of its duplicate acknowledgement. | Validate the envelope and look up the retained ID/type within the transaction before resolving routes for new events. Test route changes and type conflicts. |
| Medium · `jobs.py:91–109`, `plugin.py:175–176` | A transient helper startup failure recovered. With default pytest capture, the managed result contained no retry diagnostic. The same test with capture disabled exposed it. | Preserve structured diagnostics independently of pytest output capture. Test capture on/off with identical retry warnings and verdicts. |
| Medium · `monitoring/pqtls.rules.yml:9–30` | The rules reported high-severity regression 24 h 10 min after the last hybrid run. Repeated evaluation made the recorded hybrid status appear younger. The promised 24-hour boundary displaced the expected warning. | Carry the actual verified run completion time through the history query. Test just inside and outside 24 h while scrapes continue. |
| Medium · `drift.py:74, 94–101` | The resolver used only its first address. On a working IPv4-only listener, a first IPv6 answer made drift inconclusive while the pinned IPv4 check matched. | Evaluate distinct approved addresses, or select a reachable address and retain it across all offers. Record untested paths; keep certificate and policy failures visible. |
| Low · `probe.py:26, 63` | A very large finite socket timeout passed validation, raised an uncaught overflow, produced no JSON and returned 1, the usual enforcement result for classical TLS. | Validate platform-supported bounds before connecting. Oversized values must exit 2 as invalid input. |
| Low · `ci/gitlab-pqtls.yml:16–24` | With invalid input and no snapshot, the probe returned 2 and the CI template returned 1. The pipeline failed, but the reason code became ambiguous. | Preserve the probe error or explicitly classify missing publication as operational failure. Test the job with a missing artifact. |

## Validity against official guidance

| Product claim or assumption | Review result | Consequence for use |
|---|---|---|
| The target is a standardized hybrid group. | Aligned. RFC 10024 defines three ECDHE/ML-KEM TLS 1.3 groups. The group IDs recognized by the collector agree with IANA. | The probe, fixture and strict profile center on X25519MLKEM768. The collector also counts the other two. Preserve this distinction in dashboards. [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| The preferred policy upgrades a client that initially sends a classical share. | Aligned for the tested builds and offer. A slash-separated first tuple negotiated hybrid. A flat colon-separated list with the hybrid group first selected X25519 in the same control. | Test the advertised-group/initial-share combination after changes to the crypto library or listener. [OpenSSL group preferences](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| A rejected TLS 1.2 offer establishes version disablement. | Insufficient as a general claim. A changed listener with TLS 1.2 enabled but incompatible ECDHE parameters rejected the offer. The exact release returned disk drift and runtime match. | Read runtime match as a result for the sampled offers. Corroborate version disablement using effective listener settings. [NGINX HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| Strict settings prevent session reuse. | Fresh and previously saved sessions produced new handshakes in the strict local tests. TLS 1.3 ticket messages still appeared. The preferred control resumed. | Check New/Reused on both sides of a change and qualify wording about ticket issuance. [OpenSSL ticket behavior](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| Access logs reveal production hybrid usage. | They measure logged HTTP requests on the observed leg. Multiple requests can share one TLS connection. Rejected handshakes can contribute zero entries. `collector/src/metrics.rs:26–37` also trusts the protocol/group pair and would count an internally inconsistent pre-TLS-1.3 record marked with a hybrid ID. | Define the denominator; watch unknowns, invalids, freshness and an independent success signal. Add a consistency check for impossible pairings. [NGINX logging](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| A successful group check proves wider PQ migration or compliance. | The check provides a specific observation of key establishment. Authentication, PQ signatures, module validation, data inventory, other termination points and organizational policy require additional evidence. | Map the result to the service owner, leg, build and data scope. Use the paper independently for the manual procedure. [NIST transition guidance](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## Baseline verification and release boundaries

- **85 Python tests passed twice**, once under Python 3.15.2 and once under Python 3.12.16 with a 3.15.2 helper. Seven Rust unit tests passed. Both NGINX log configurations counted 100 requests in the executable smoke tests. Native NGINX drift tests, both Prometheus rule suites, and Alertmanager firing/recovery to a local Slack-compatible receiver passed.
- A clean-database stress test admitted one of eight concurrent submissions and acknowledged seven duplicates in each of ten rounds. The published one-worker-per-database limitation and bounded crash replay are meaningful deployment constraints.
- Both the packaged NGINX policy tests and the independent OpenSSL matrix passed on loopback. Missing evidence remains around production throughput and tail latency, target service-discovery changes, heterogeneous clients and replicas, and transports such as QUIC. The local Slack receiver establishes message formatting/routing on that setup.
- **Open-source publication needs an owner decision.** The 51-entry ZIP contains source, a wheel, a Linux x86-64 collector and docs. It contains no top-level LICENSE, and the Python and Rust manifests declare no license. Choose the intended redistribution terms and add the corresponding text and metadata before advertising the release as open source. [Open Source Definition](https://opensource.org/osd)
- **Release promotion.** First close H1–H5 and rerun their acceptance tests alongside the shipped suites. Then stage with real application clients, read-only config inputs, per-replica identities and a measured rollback. Document the collector freshness limitation before using it as an unattended alert source. Production performance and a hosted CI run of the enforcement pair remain separate validation work.
