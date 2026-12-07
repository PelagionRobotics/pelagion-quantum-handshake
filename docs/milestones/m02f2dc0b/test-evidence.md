# PQ-TLS 0.10.0 local delivery evidence

> **About this public repository.** The public history starts from a snapshot taken on 2026-12-07. The commits, branches, pull requests and `.temp/` receipts named in these records belong to the earlier private development history and are not published here.

The local delivery uses the exact P2-T09 replacement candidate. The owner scoped Phase 3 to local review and verification. The staging pilot, provider and cloud-example checks, remote branch operations and release publication were outside that closeout. The hosted and cloud entries below describe prior Phase 2 receipts, except the later owner-authorized GitHub follow-up in [Subsequent hosted sandbox check](#subsequent-hosted-sandbox-check).

| Item | Identity |
|---|---|
| Local delivery branch | `milestone/m02f2dc0b-local-delivery` |
| Comparison base | Cached `origin/main` at `f25cad1e09ee74b244bbdd3fd19352ea50eca1f4916a4fc14a441dd7d40748a0`, including the prior merged preview PR #1 |
| Independent Phase 2 review input | `2fe1e3aa090797f42f3cffa16921e4b34123b3c88ea49ccb399d17cf459626b9` and the superseded wheel. See the [review ledger](review-ledger-m02f2dc0b-P2-20261205-0458.md). |
| Final reviewed package build | `72f0cba7af9836c2a6915a091659b256a3b1c22547ed6eb84529ec7184266b36` |
| Retained candidate | `pytest_pqtls-0.10.0-py3-none-any.whl`, 115,162 bytes, SHA-256 `16921ee6d9cbcf149b23bdf485a1f939068e3c5e2342f4165c9c5a3361f6d472` |
| Detached `SHA256SUMS` | 15 entries, file SHA-256 `686e887cefe0b5a95051ef48cd915893157c1400e55fca701cc5a1123d4bc219` |
| Detached `release-manifest.json` | SHA-256 `da9e6cf280e1a01fe6cb5bfdb902e4aaeb81212e79b966162b4102371bf8ab24` |
| Detached `THIRD_PARTY_NOTICES.md` | SHA-256 `c57ca0febe8d759bb08d40968f50148ce28944875b19ac12cc0d810baa0823e2` |

## Phase 3 local closeout measurements

The retained detached set passed all 15 checksum entries. The fresh WSL run used isolated CPython 3.15.0rc2 with OpenSSL 3.5.9. All 34 installed Python modules matched the retained wheel byte for byte. The installed Orders scan found two routes, one unresolved HTTPX outbound and zero diagnostics. The selected installed suite passed 35 cases in 35.00 seconds with zero skips, including local GitLab, report generation with ReportLab blocked, offline PR policy, the synthetic reparse regression and the local TLS upload fixture.

The WSL command below shows the recorded selection. `PQTLS_CANDIDATE_WHEEL` selected the retained wheel and `PQTLS_WHEEL_SITE` selected the isolated installed site-packages. `TOOL` names the merged checkout’s toolkit tree and `OUT` names the local run directory.

```sh
candidate.MGtrZ9/runtime-test/bin/python3.15 -I -B -m pytest -q -rs \
  --capture=sys --tb=short -p no:cacheprovider --basetemp "$OUT/pytest" \
  "$TOOL/tests/test_release.py::test_explicit_candidate_wheel_payload" \
  "$TOOL/tests/test_release.py::test_installed_core_report_without_reportlab" \
  "$TOOL/tests/test_release.py::test_gitlab_job_with_loopback" \
  "$TOOL/tests/test_reporting.py" "$TOOL/tests/test_pr_gate.py" \
  "$TOOL/tests/test_discovery.py::test_scan_skips_windows_reparse_entries" \
  "$TOOL/examples/test_upload.py"
```

The fresh Windows smoke used CPython 3.10.18 with OpenSSL 1.1.1w and `-I -S -B`. It invoked the scanner through the installed console-script metadata, and all 34 installed modules matched the retained wheel byte for byte. The offline Orders result was the same two routes, one unresolved HTTPX outbound and zero diagnostics. See the [earlier validation matrix](#phase-2-source-and-installed-gates) for the broader Phase 2 test suite.

The offline [first-run example](../../first-run.md) passed after a fresh WSL installation into an isolated site directory. Pip ran with `--no-index --require-hashes --only-binary=:all:`. The install report confirmed 11 local archive hashes against the audited WSL core pins. The installed scanner found two routes, one unresolved HTTPX origin and zero diagnostics on the documented example.

After the delivery review, the offline first-run commands gained `--find-links .`. The handoff wheelhouse holds dependencies only, so pip must also find the project wheel in the current directory. On 2026-12-06, the revised PowerShell commands ran on Windows CPython 3.10.18 with OpenSSL 1.1.1w, using the `windows-310-core` pins and the checked handoff wheelhouse. They installed the 15 profile packages. The installed scanner found the same two routes, one unresolved `ORDER_SERVICE_URL` outbound and zero diagnostics. The previous command, without `--find-links .`, failed with no matching distribution for `pytest-pqtls==0.10.0`. The revised Linux command passed a Bash syntax check only.

At `a83c746`, the documentation check verified 47 new local link paths and anchors across 11 Markdown files, and the independent reviewer resolved 90 distinct local references. Whitespace checks passed. The final commit `a4aaf22` also updated the [discovery guide](../../../pytest-pqtls/discovery/README.md). At that head, `.github/` and the toolkit's `src/` and `tests/` trees match the reviewed package build. Under `pytest-pqtls/`, only the discovery guide differs, and the wheel does not contain it. The historical wheels, PDFs and tracked `SHA256SUMS` match the preview merge. The [PR draft](#pr-draft) uses `main` and the local delivery branch. The handoff records the final commit and prefilled URL. GitHub needs the branch before it can open the comparison.

The separate local offline wheelhouse matched 28 unique dependency archive hashes and all 7 profile pins against the audited manifest. It stays outside the reviewed release set. [Offline installation](release-inventory.md#install-with-the-reviewed-wheel)

A fresh two-worker source suite returned 478 passed, 8 skipped in 111.62 seconds. It ran on `a4b7ef0`, a draft of `a83c746` that was amended before the merge and is not on `main`. Its `pytest-pqtls/` tree `39feca61d5666dc038bb51351a9963c5f9fb61cc941253d436c4fe3ceee77991` is identical in `a83c746` and the package build `72f0cba`. The selection excluded the cloud-example comparison, infrastructure inventory and CBOM. The final commit changed only the discovery guide, so the source and test inputs are unchanged.

## Exact wheel reproduction

A fresh offline build from the recorded package snapshot `72f0cba` matched the retained 0.10.0 wheel byte for byte. Both files measured 115,162 bytes and SHA-256 `16921ee6d9cbcf149b23bdf485a1f939068e3c5e2342f4165c9c5a3361f6d472`. The run checked the exact CPython 3.15.0rc2 executable hash, pip 26.2.1, the audited setuptools 84.2.1 archive and its 17 notices, and `SOURCE_DATE_EPOCH=1796446667`. Both builds used `python -B -m pip --isolated --disable-pip-version-check wheel --no-index --no-deps --no-build-isolation --no-cache-dir`. `cmp` exited 0 and all 15 detached checksums passed again. The verification reused the existing reviewed candidate as the release artifact. [Release inventory and provenance](release-inventory.md#phase-2-verified-replacement-candidate)

## Phase 2 source and installed gates

Source verification tested `4a5d9ddaf13481c73f26c014796f1d8f4f7003eb7006c14b4dd340ef13698760` on WSL2 Linux x86-64, CPython 3.15.0rc2, OpenSSL 3.5.9, pytest 9.2.0 and pytest-xdist 3.8.0. The source checkpoint and package build revision had matching toolkit and CI inputs. The following commands show the recorded argument lists with interpreter and scratch paths shortened.

```sh
"$PY" -B -m pytest -q -rs --capture=sys --tb=short -p no:cacheprovider --basetemp "$SERIAL_TMP" tests examples
"$PY" -B -m pytest -q -rs --capture=sys --tb=short -p no:cacheprovider --basetemp "$XDIST_TMP" -n 2 tests examples
cargo test --manifest-path collector/Cargo.toml --locked --offline
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

| Gate | Recorded result |
|---|---|
| P2-T01 source baseline | Serial and two-worker suites each passed 582 with 8 skips at `19ab97283b9fc7ab29750b697ca16f484b22c4a92c8eb42ffa953b594bbf6dfd`. |
| P2-T09 final source | Serial passed 589 with 8 skips in 242.26 s. Two workers passed 589 with 8 skips in 116.35 s. Six skips required private inputs and two required an installed wheel. |
| P2-T09 collector and monitoring | Locked offline Cargo 1.99.1 passed 7 tests. Prometheus 3.5.0 passed both rule suites. Dependency consistency, qualified tool digests, whitespace, PDF and archive guards exited 0. |
| P2-T02 earlier installed wheel | The superseded candidate passed 584 with 6 skips. Its WSL import, launcher, plugin and release payload checks passed. |
| P2-T09 exact installed wheel | WSL passed 591 with 6 skips in 265.58 s. The interpreter used a private runtime view and imported the candidate from installed site-packages. The candidate ZIP, blocked-ReportLab and installed reporting gate passed 38 with zero skips. WSL stable 3.15.2/OpenSSL 3.5.10 passed five installed fixture and GitLab loopback cases with zero skips. |
| P2-T09 Windows offline | The installed Orders scanner on CPython 3.15.0rc3 and 3.10.18 found `/health`, `/orders`, one unresolved `ORDER_SERVICE_URL` outbound and zero diagnostics. The 3.10.18 synthetic reparse regression passed once with zero skips. The Windows evidence covers offline behavior. |

See the [source gate checkpoint](todo.md#p2-t09-final-source-gates-while-the-build-decision-is-pending) and the [replacement candidate checkpoint](todo.md#p2-t09-replacement-candidate-verified). The Phase 2 source command receipts have original basetemp paths under `test-evidence/p2-t09-source-only.Fw76Z6`.

The package builder took a Git archive at the recorded revision and set `SOURCE_DATE_EPOCH=1796446667`. It ran `python -m pip --isolated --disable-pip-version-check wheel --no-index --no-deps --no-build-isolation --no-cache-dir` using CPython 3.15.0rc2, pip 26.2.1 and setuptools 84.2.1. The backend archive SHA-256 is `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2` and its 17 notices were retained. This was the one approved P2-T09 replacement build. The separate T26 candidate had two byte-identical builds. See the [inventory and rebuild recipe](release-inventory.md).

The Phase 2 installers used isolated offline hash-required wheel installs and checked the resolved artifacts. The profile counts include the replacement wheel.

| Host and interpreter | Core archives | Test archives |
|---|---:|---:|
| WSL CPython 3.15.0rc2 | 11 | 18 |
| WSL CPython 3.15.2 | 11 | 18 |
| WSL CPython 3.10.22 | 14 | — |
| Windows CPython 3.15.0rc3 | 12 | — |
| Windows CPython 3.10.18 | 15 | — |

## Requirement and independent review trace

The [Phase 2 acceptance matrix](todo.md#p2-t07-acceptance-and-debt-reconciliation) joins the task IDs to the focused receipts. The counts below come from the earlier task runs.

| Requirement | Focused evidence |
|---|---|
| H1–H5 | P1-T01 covered managed exits and raw status (57), T03 bounded readiness (23), T02 worker-loss and complete serial/parallel results (32), T04 protected drift inputs (30) and T05 deadline helper cleanup (65). |
| REQ-01–03 | P1-T07–T09 covered SARIF structure/location/stable identity (33), new-only GitHub gating and structured inconclusive results (22) and CycloneDX 1.6 CBOM mapping (36). |
| REQ-04–05 | P1-T10–T14 covered Python, JS/TS, Go, Java, C/C++ and Rust discovery (60, 107, 148) and infrastructure/KMS, cluster and signing evidence (105, 136). |
| REQ-06–08 | P1-T15–T19 covered SSH, SMTP, IMAP, POP3 and PostgreSQL evidence (36, 64, 101), bounded offline packet capture (82) and local MCP/CLI parity with allowlist and unresolved inputs (70). |
| REQ-09 | P1-T20 passed 7 focused ML-KEM cases and P1-T21 passed 23 focused ML-DSA and SLH-DSA cases without skips using separately approved local inputs and the OpenSSL reference. Those runs covered known answers, deliberate mismatches and unprovisioned cases. The standard installed suite skipped two ML-KEM and four signature cases because the private inputs were absent. Vectors are excluded from the retained set. |

P2-T08 recorded the independent review. P2-T10 fixed the managed runner publication result. On the superseded wheel, a metrics write to an existing directory returned managed exit 1 despite the publication error. The replacement preserved raw pytest exit 1 and returned managed exit 1 for the ordinary failing test and exit 2 with `metrics_write_failed` for the failed requested write. Both inline and queued-worker entry points reproduced those exits and matched the persisted reports. The source focused gate passed 77 cases. P2-T12 aligned the default and crypto walkers with the infrastructure scan's reparse-point boundary. The five-file focused source suite passed 177 cases, and the final Windows synthetic reparse case passed. P2-T11 marked the archived comparison procedure historical, P2-T13 aligned demo and development setup, and P2-T14 clarified the superseded wheel, exact toolchain and detached showcase dependencies. [Independent findings and rulings](review-ledger-m02f2dc0b-P2-20261205-0458.md)

## Local observations and CI records

| Check | Observation point and result |
|---|---|
| Local fixture and endpoint | The fixture measured completed requests at the temporary loopback TLS helper. The endpoint probe measured a certificate- and hostname-verified handshake initiated by the probe. The P2 loopback showcase had Hybrid for each, drift Match and collector Observed. An offline source finding identifies code, and an unresolved mapping stays unresolved. These observations cover their tested clients, connection legs and inputs. |
| P2-T03 terminator and drift | Qualified NGINX 1.30.8/OpenSSL 3.5.9 on owned loopback served 4 of 4 requests per RSA and ECDSA profile under `prefer` and 2 of 4 under `require`. Strict rejected classical-only and TLS 1.2 offers. The installed pre-review candidate passed disk-only and runtime-only mismatch, invalid config, trust failure and recovery controls. |
| P2-T03 collector | The pinned Linux x86-64 collector counted one hybrid and 99 classical requests for each buffered and unbuffered NGINX log preset, with exactly 100 records each. Each increment represents a request as logged by that terminator. A Windows-backed WSL filesystem rotation anomaly led to a rerun in private Linux tmpfs, where rotation, replay and retry passed. |
| P2-T04 and P2-T09 GitHub private sandbox | Earlier trusted manual dispatch and its exact-wheel rerun returned baseline 0, new finding 1, incomplete 2 and upload fallback 1. The original fingerprint was unchanged and downloadable SARIF matched the recorded artifact digests. The automatic PR trigger produced no observed run in the earlier sandbox window. Code scanning returned HTTP 403, so the verified delivery path is the SARIF artifact. |
| P2-T04 and P2-T09 GitLab | The earlier 40 selected installed consumer cases passed, including the GitLab template with local loopback and reporting enabled or disabled. The replacement repeated installed GitLab cases in the stable WSL gate. Reports were HTML and JSON, and the gate verdict remained independent of reporting. The observation was the local Bash job. |
| P2-T05 Grafana | Chrome 158.0.8127.108 with Playwright rendered the dashboard using a scratch loopback bridge after Docker host networking failed to reach Windows loopback. Tab reached the skip link and subsequent controls. Keyboard selected service, environment and time range. Removing a synthetic probe snapshot produced a missing-evidence row, and restoring it recovered the input. The bridge UI showed No data in collector charts. Native Narrator yielded no spoken capture. The owner accepted the keyboard and accessibility-tree scope. |
| Earlier cloud-example receipts | Phase 2 recorded offline AWS, GCP, Azure and cloud sample checks. A separate historical comparison against the archived 0.8.0 demo wheel initially returned 1 for the case of `x25519`, and offline revalidation of the original evidence matched both policies after correcting that comparison. These are historical offline and loopback observations. The Phase 3 scope excludes the cloud example and every live provider, so there is no new provider, upgrade, rollback or cost measurement. |

The supporting checkpoints identify the original command outputs and prior owner decisions. [Local integration](todo.md#p2-t03-local-integration-completion) · [CI consumer paths](todo.md#p2-t04-hosted-and-local-ci-completion) · [Grafana](todo.md#p2-t05-live-showcase-checkpoint) · [Historical comparison](../../test-debt-backlog.md)

## Subsequent hosted sandbox check

The owner later authorized a GitHub-only follow-up on the private synthetic sandbox. Its trusted base `b660f99ef0fd3092079d05cc0ce8328aabf01ef0` switched the fixture workflow to the standard `pull_request` event with a read-only token. GitHub reported all four fixture PRs open and mergeable. It listed zero `pull_request` and zero `pull_request_target` runs after the fixture updates and baseline PR reopen. The Actions setting allowed workflows and the workflow was active. Automatic triggering remains unverified.

The same updated workflow completed all four manual controls on the audited wheel. Baseline, new, incomplete and fallback returned `0`, `1`, `2` and `1`. All four downloaded artifact ZIPs passed GitHub’s reported SHA-256 checks and their SARIF matched the earlier audited outputs byte for byte. The repository reported Code Security disabled and the code-scanning endpoint returned HTTP 403. Hosted GitLab and inline annotation on the private sandbox have no qualifying run. The local closeout above predates this sandbox follow-up.

### Public synthetic control

A separate public sandbox held a three-file synthetic fixture with its own Git history. GitHub listed zero automatic `pull_request` runs 162 seconds after PR creation. The same workflow passed on manual dispatch. The repository reported Actions enabled and returned an empty event-policy list. The public test used no PQ-TLS wheel or project source.

GitHub processed a zero-result SARIF baseline on `main` and one synthetic finding on the public sandbox’s PR #1 at exact merge revision `4dae477a120fedfe767dbb959e24b86b4daeec8a`. The PR alert instance and successful check’s annotation both identified `fixture.py:3`. This verifies inline SARIF on the public sandbox. The existing private sandbox’s Code Security setting is a separate constraint.

## Retention and license boundary

The retained set belongs in `.temp/retained-releases/pqtls-0.10.0/` under the original project checkout, outside milestone scratch. The path is checkout-local and ignored by Git. A checkout of the review branch supplies the tracked guidance. The local operator supplies the retained set separately. Keep its file tree intact and verify from its root.

```sh
sha256sum --strict -c SHA256SUMS
```

The selected set contains the MIT core wheel, detached manifest, notices and checksum file, two owned CI files and ten opt-in showcase source files. The wheel declares `[test]` and provides HTML and JSON reporting without ReportLab. The archive inspection covered metadata, entry points, project license and RECORD. The seven audited install profiles and their exact transitive selections are scoped by the manifest and applicable notices. The earlier license audit tied cryptography 51.0.1 to static OpenSSL 4.1.1 and `asn1 0.25.1`, and CFFI 2.1.1 to the recorded WSL and Windows libffi inputs. The validation host, build tools and owner exceptions have their own scope. [Runtime audit](runtime-license-audit.json) · [Tool audit](tool-license-audit.md)

The showcase references Grafana OSS under AGPL-3.0-only with component-specific terms, and Prometheus and node-exporter under Apache-2.0. The manifest records the Linux amd64 image digests observed in Phase 2. The shipped Compose source selects tags. The detached showcase files require toolkit files from the matching checkout. The detached set excludes dependency wheels, runtimes, tools, images, historical binaries and PDFs, private vectors, and full-tree archives. The preserved detached manifest records the earlier Phase 2 state and keeps `publish_ready: false`. [Collector rules](../../../pytest-pqtls/collector/examples/pqtls-live.rules.yml) · [Monitoring rules](../../../pytest-pqtls/monitoring/pqtls.rules.yml) · [Inventory](release-inventory.md)

## Local install and recovery

1. Verify the detached set and keep a separate copy of the previous approved wheel, its matching profile requirements, and evidence. Install the candidate into a new local environment from the reviewed wheelhouse and matching hash pins. [Offline installation](release-inventory.md#install-with-the-reviewed-wheel)
2. Run `pqtls-scan --help` and the offline Orders scan from the new environment. Check the two routes, unresolved outbound and zero diagnostics. For a TLS smoke check on Linux or WSL2 use the group-aware local fixture and retain the original exit plus fresh evidence. Windows acceptance is the offline scan. [First run](../../first-run.md)
3. Keep the existing environment during the check. If the candidate fails, switch the local command or CI entry point back to the previous verified environment and run the same offline smoke check. For an owned NGINX loopback policy exercise, restore the previous directives, run `nginx -t`, reload the local instance and check fresh connections. Preserve the failed candidate's outputs for comparison. [NGINX policy and recovery](../../../pytest-pqtls/nginx/README.md)
4. For a managed exit 2, use the saved job report and raw pytest status to find the operational failure. If evidence publication failed, correct the metrics path or permissions, rerun into a writable location, and check the new persisted report. [Managed execution](../../../pytest-pqtls/execution/README.md)

## 0.10.0 release notes

- Adds offline crypto inventory and discovery, SARIF and CBOM output, and a CI gate for new findings.
- Adds bounded protocol probes and offline packet capture analysis, plus local MCP access to discovery results.
- Improves managed-run verdicts, setup deadlines and NGINX drift evidence. The wheel provides HTML and JSON reporting.
- The verified preview covers Linux and WSL2 for local TLS and Windows for offline scanning. The upstream showcase has separate licensing and setup requirements.

## PR draft

**Title** Finalize PQ-TLS 0.10.0 local delivery

Finalize the 0.10.0 handoff on the merged preview baseline. This updates the first-run and release guides and consolidates the exact wheel, prior review and local verification.

### Validation

- 35 installed WSL cases passed. The Windows offline scan reproduced the expected Orders findings.
- The offline first run verified 11 pinned archives. All 15 detached release checksums passed.
- Cloud testing and the live staging pilot are deferred for this delivery.
