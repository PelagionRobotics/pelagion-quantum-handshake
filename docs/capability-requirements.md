# Capability requirements

Version 0.10.0 closes the five inherited reliability findings and implements REQ-01 through REQ-09 within their tested boundaries. REQ-02's automatic PR triggering and code-scanning upload remain unverified. P1 covers CI adoption, P2 expands inventory and protocol coverage, and P3 covers specialist workflows. The original implementation notes below use the 0.9.1 baseline. [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md) · [Development queue](development-queue.md) · [0.9.1 local setup record](local-setup.md)

## Shared evidence contract

Keep the six installed scripts (`pqtls-scan`, `pqtls-scan-check`, `pqtls-report`, `pqtls-run`, `pqtls-drift`, `pqtls-check`) and the `pqtls` pytest plugin and `pq_tls_server` fixture. The MIT-licensed WSL editable 0.9.1 baseline returned 0 for scanner help and the orders scan: one `app.py`, `/health` at line 10, `/orders` at line 15, one unresolved HTTPX `ORDER_SERVICE_URL` at line 18, and zero diagnostics. Preserve the current Python, Java and Kotlin discovery scope and scanner JSON `schema_version: 1` by default on stdout, with progress on stderr. New formats and detectors are opt-in. [Orders fixture](../pytest-pqtls/examples/orders) · [Discovery guide](../pytest-pqtls/discovery/README.md)

Keep source declarations, configured or mapped origins, verified negotiations, fixture-local exchanges and request-log observations distinct. Mapping is not a measurement; a verified probe is not evidence that the application client negotiated the same group; fixture exchanges and terminator request counts are not interchangeable. Do not infer missing origins, algorithms or trust. `pqtls-scan-check` report-only mode exits 0 after writing the report, including classical findings, and 2 on invalid input. Its enforcer returns 0 for complete coverage with at least one matched check and all results hybrid, 1 for a conclusive classical result with complete coverage, and 2 for insufficient evidence. Insufficiency takes precedence without erasing observations.

Use scan-root-relative POSIX paths and positive 1-based lines only when safely located; omit unknown coordinates rather than guessing. Rule IDs are fixed names for detection semantics. Derive versioned source finding keys from the rule, relative path and a semantic anchor such as a containing symbol and normalized declaration or resource/property. Distinguish identical anchors in the same scope by deterministic occurrence order. Asset keys include the evidence and asset kinds and use a source anchor or a stable observation/target reference as appropriate. Unlocated evidence can use a traceable non-source identity; without one, keep it unresolved rather than invent a gate key. Do not key on mutable severity, messages, line numbers or absolute developer paths. Unchanged inputs repeat the same keys; lines are display coordinates, and run timestamps are not identity.

## P1 · CI adoption

### REQ-01 · SARIF export

**Status** Verified locally with SARIF 2.1.0 schema, source location and stable identity checks. **Owner** Discovery and reporting maintainer. **Dependencies** Finding records and the chosen consumer’s supported SARIF schema. Provides the export for REQ-02.

An application engineer needs a source finding that code scanning can place on a review line. The orders inventory already reports relative paths, lines and static finding types in JSON. The combined command also maps findings to observations or unresolved destinations. Add publishable SARIF with a stable rule ID, relative file path, line, severity and message. Preserve whether each item is static, observed or unresolved. Document which evidence has a valid source location.

**Acceptance** Export a fixture with a known source location, validate against the consumer’s supported schema, resolve the location to the expected line and repeat the run to confirm stable IDs. An unresolved origin stays unresolved. Cite a mapped observation separately where it has a traceable source.

**Recommendation** Build a small mapper over existing finding records. Evaluate reuse of the PostQuant or QuantaKrypto core writer if it preserves evidence classes and passes the distribution review.

### REQ-02 · GitHub pull-request integration

**Status** Local gate logic and prior private sandbox dispatch verified. Automatic PR triggering and code-scanning upload are open. **Owner** CI maintainer. **Dependencies** REQ-01, stable baseline matching and reliable verdicts after H1–H5.

A maintainer needs pull-request feedback and an option to gate newly introduced findings. The shipped [GitLab job](../pytest-pqtls/ci/gitlab-pqtls.yml) runs existing checks and makes deployment reports opt-in. Add a reusable GitHub Action or workflow that runs the toolkit, uploads SARIF to code scanning where available and compares against a baseline for gating.

**Acceptance** In a test repository, introduce one known finding alongside one pre-existing finding. Verify the review line and gate only the new finding. Verify that an interrupted or inconclusive run retains its own verdict. Document upload permissions and the fallback artifact when upload is unavailable.

**Recommendation** Build a thin integration around the existing CLI and preserve the GitLab path. Compare the QuantaKrypto Action’s documented baseline behavior and review the exact CI actions, versions and runtime before adopting any of them.

### REQ-03 · CycloneDX cryptographic bill of materials

**Status** Verified locally with CycloneDX 1.6 schema and stable asset references. **Owner** Reporting maintainer. **Dependencies** A declared CycloneDX schema version and stable asset references. Incremental coverage from REQ-04 and REQ-05.

A security reviewer needs a machine-readable list of cryptographic assets and the evidence behind them. The 0.9.1 JSON reports include observed TLS groups and source mappings. Export representable, verified assets first and document which CycloneDX fields the available evidence can populate.

**Acceptance** Validate a fixture BOM against its declared schema. Trace an observed group to its endpoint observation, label a source-only asset and leave unresolved algorithm fields unknown. Repeat the fixture run and compare stable asset references.

**Recommendation** Build a mapping from PQ-TLS evidence and evaluate a licensed CycloneDX library or an adapter to the documented PostQuant or QuantaKrypto core inventory output. Select the schema and review the exact integration before committing to a dependency.

## P2 · Inventory and protocols

### REQ-04 · Algorithm inventory and contextual risk grading

**Status** Verified locally for bounded Python, JS/TS, Go, Java, C/C++ and Rust patterns. **Owner** Discovery maintainer with an application-security reviewer. **Dependencies** Source-location conventions, language fixtures and a documented readiness policy. Supplies additional evidence for REQ-03.

An engineer planning migration needs to find cryptographic uses in Python, JS/TS, Go, Java, C/C++ and Rust. The current scanners recognize selected HTTP patterns, including Java and Kotlin Spring routes. Add algorithm, location, use and confidence, with explainable severity and readiness grading. Give a migration recommendation when the evidence supports one. Preserve Kotlin/Spring route discovery.

**Acceptance** For every claimed language, demonstrate a positive fixture, an unrelated look-alike and a known blind spot. Distinguish a legacy hash used as a non-security checksum from one used in authentication. Show how a fixture with uncertain context affects grading and explain the confidence.

**Recommendation** Use the shared fixtures below for any later PostQuant or QuantaKrypto core comparison. Keep original tool provenance and tool-specific scores visible if importing results is approved.

### REQ-05 · Infrastructure cryptography inventory

**Status** Verified locally with literal and unresolved configuration fixtures. **Owner** Infrastructure discovery maintainer. **Dependencies** Per-surface fixtures and a source-evidence contract. Supplies configuration assets for REQ-03.

A platform engineer needs to locate crypto policy in Terraform/OpenTofu, cloud KMS references, Kubernetes, cert-manager, Istio and artifact-signing configurations. The cloud validator checks bundled project templates offline. `pqtls-drift` independently measures approved NGINX configuration and live behavior. Define inventory coverage separately for each configuration surface.

**Acceptance** Locate a known resource and property in an offline fixture for each claimed surface, preserve its file location and distinguish a literal policy from an unresolved variable. Label declarations as configuration evidence even if they have never been deployed.

**Recommendation** Evaluate QuantaKrypto core detectors against shared offline fixtures. Reuse the shipped cloud templates where applicable and preserve the independent NGINX drift measurement.

### REQ-06 · Additional protocol checks

**Status** Verified with owned loopback or recorded SSH, SMTP, IMAP, POP3 and PostgreSQL cases. **Owner** Protocol maintainer. **Dependencies** Reliable check verdicts, a documented evidence schema and owned fixtures for each protocol.

An operator needs to measure explicitly configured SSH, SMTP, IMAP, POP3 and PostgreSQL services. The existing verified HTTPS probe observes a TLS group from its own connection and the combined command links configured HTTP origins to observations. Specify what can be learned for each added service and keep transport and trust semantics explicit.

**Acceptance** Use an owned loopback service or recorded fixture per adapter. Distinguish offered algorithms, selected algorithms, completed negotiation and insufficient evidence. Unsupported services and failed trust checks return an explicit reason.

**Recommendation** Evaluate qProbe as an adapter. Compare its reported evidence with the existing verified HTTPS probe before normalizing results. Keep endpoint selection explicit and scope checks to services the operator owns.

## P3 · Specialist workflows

### REQ-07 · Offline packet-capture analysis

**Status** Verified locally with bounded TLS and SSH capture fixtures. **Owner** Network evidence maintainer. **Dependencies** A bounded offline capture reader, documented fixtures and a separate flow-evidence type.

A network operator without NGINX logs needs to inspect a supplied PCAP. The Rust collector counts request-bearing NGINX log entries. Add an offline source of flow-level evidence and define protocol, capture completeness and visibility limits.

**Acceptance** A known TLS or SSH capture identifies the expected flow and distinguishes offered and selected algorithms where observable. A partial capture remains unknown. Preserve the difference between flow counts and NGINX request counts. If QUIC is proposed, specify and test it separately. Verify operation on a machine without CipherIQ installed.

**Recommendation** Build a focused MIT reader or review an MIT- or Apache-2.0-licensed reader with suitable limits. Use CipherIQ only as prior art.

### REQ-08 · MCP integration for coding agents

**Status** Verified locally with a repository-owned stdio client, Orders scan parity and structured error controls. **Owner** Agent tooling maintainer. **Dependencies** Stable CLI or library evidence contracts. REQ-06 can extend the scope after the HTTPS workflow.

A coding-agent user needs documented, machine-readable project tools for local source inventory, reading evidence and checking explicitly configured endpoints. The 0.9.1 command-line tools already produce JSON, and the repository ships [agent skills](../AGENTS.md). Add MCP discovery and tool contracts while preserving those skills.

**Acceptance** A compatible MCP client discovers the tools and returns the same orders findings as the CLI. Invalid parameters, unmapped destinations and unavailable runtime capabilities yield structured errors or inconclusive results.

**Recommendation** Wrap the existing library or CLI and compare against QuantaKrypto’s documented MCP design. Select and review a protocol implementation or SDK before distribution.

### REQ-09 · Cryptographic implementation conformance testing

**Status** Approved focused runs verified known answers and deliberate mismatches. Standard runs skip the six private-input cases. **Owner** Cryptographic test maintainer. **Dependencies** Identified reference vectors, a reference implementation, an adapter contract and provenance and license review for each selected artifact.

A cryptographic implementation maintainer needs to check ML-KEM, ML-DSA and SLH-DSA behavior against identified vectors. The shipped application-client and endpoint tools observe TLS negotiation. Add a separate vector-based workflow recording algorithm, implementation, vector-set provenance and test result. Keep formal certification claims separate.

**Acceptance** A referenced known-answer vector passes for a reference implementation and a deliberately mismatched expected output fails. Report missing vector coverage explicitly and identify which vector sets and implementations ran.

**Recommendation** Evaluate Sieve or another maintained harness as an optional adapter. Keep vector outcomes distinct from TLS evidence and review the exact vectors and adapters before bundling them.

## Opt-in acceptance matrix

The matrix records the original acceptance design. Consult the current toolkit guides for command syntax and the reviewer test evidence for measured coverage. [Discovery guide](../pytest-pqtls/discovery/README.md) · [Protocol guide](../pytest-pqtls/protocols/README.md) · [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md)

| Requirement | Original entry point and evidence rule | Identity or mapping | Acceptance fixture | Dependency choice and evidence boundary |
|---|---|---|---|---|
| REQ-01 · T07 | `pqtls-scan` / `pqtls-scan-check` with `--format sarif`; SARIF 2.1.0, GitHub subset. | Fixed `ruleId`, stable `partialFingerprints` from finding identity. Use `physicalLocation` with a URI-escaped root-relative POSIX `artifactLocation.uri` and `region.startLine` only where evidenced. | Orders known lines and repeat run; source-only, mapped observation, unresolved and unlocated cases; schema positive/negative controls. | Native mapper. No fabricated locations: unresolved evidence can retain a real declaration location, but neither a mapped target nor a successful observation is inferred. Keep unlocated evidence in the report artifact rather than claiming a review annotation. |
| REQ-02 · T08 | Reusable opt-in GitHub workflow; gate v1 compares trusted baseline and candidate: 0 complete with no introduced gated finding, 1 complete with an introduced finding, 2 incomplete or missing baseline. | Compare REQ-01 stable keys, not message text, line or upload status. Bind upload artifact to the intended repo and revision. | Old and new issues together, no-change control, incomplete run and upload-unavailable artifact fallback; authorized hosted check later. | Thin CLI integration; review exact action pins. Untrusted PR job has no upload privileges or secrets; only the separate uploader gets `security-events: write` and the read scopes it needs. It never runs PR code. Preserve GitLab. An artifact or upload is not a passing gate. |
| REQ-03 · T09 | Opt-in `python -m pytest_pqtls.discovery.cbom` over evidence JSON; CycloneDX CBOM 1.6. | Stable `bom-ref` per asset; `cryptographic-asset` component and `cryptoProperties.assetType` where supported, with source or observation reference and evidence kind in linked metadata/properties. | Schema positive/negative controls; observed TLS group traces to its check, source-only asset is labeled, unresolved algorithm stays unknown, refs repeat. | Native mapper. Omit unknown algorithms or retain explicit unresolved metadata without inventing an asset or filling optional algorithm properties. |
| REQ-04 · T10–T12 | `pqtls-scan --crypto-inventory`; source inventory v1: algorithm, use, confidence and explained severity/readiness. | Shared finding keys, with qualified API and use context as anchors; grade is not identity. | Language triples below; checksum versus authentication and existing Java/Kotlin Spring route controls. | Bounded repository-owned recognizers, no upstream grammar. Grade only supported context; uncertain use gets a reason, not a definitive grade or a runtime claim. |
| REQ-05 · T13–T14 | `pqtls-scan --infra-inventory`; configuration inventory v1: resource, property, source and resolution state. | Relative path plus resource and property anchor; link eligible declarations to CBOM, separately from live drift. | Literal and unresolved controls for each surface below. | Native bounded readers, no copied grammar or provisioning. A policy or variable reference is not proof of deployment or effective policy. |
| REQ-06 · T15–T17 | `pqtls-check --protocol <adapter>` for a configured target; protocol evidence v1 separates offered, selected, completed and trust status. | Named configured endpoint plus protocol, host/port and trust configuration reference; no target discovery or generic network scanning. | Owned loopback or known recorded cases per adapter: verified, refused/unavailable and failed trust. | Scoped native or owned-fixture path; keep HTTPS independent. An offer, selection, or recorded exchange is not a verified live result. See protocol boundaries below. |
| REQ-07 · T18 | `python -m pytest_pqtls.discovery.pcap` for a supplied capture; offline flow evidence v1. | Capture digest plus direction-normalized TCP tuple and stream occurrence; not an HTTP request ID. | Sanitized synthetic TLS and SSH captures with known offers/selections, partial/truncated, unsupported and limit controls; independent of CipherIQ. | Bounded native reader. Unknown when incomplete, unsupported or over limit; no trust inference, live capture or QUIC. TLS HelloRetryRequest is not a final selection. |
| REQ-08 · T19 | `python -m pytest_pqtls.discovery.mcp`; MCP 2025-11-25 over UTF-8 newline-delimited JSON-RPC 2.0 stdio. | Versioned tool contracts reuse CLI evidence IDs. Authorize only named configured endpoints and canonical configured repo/evidence roots. | Repository-owned pytest client pinned at the implementing revision: initialize, discover tools, orders parity and bounded structured negatives. | Native stdio adapter, no external SDK; reject outside paths, symlink escapes, unconfigured targets and arbitrary commands. A successful tool response can still report insufficient evidence. [MCP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) |
| REQ-09 · T20–T21 | `python -m pytest_pqtls.conformance`; vector evidence v1 reports pass, mismatch or unavailable. | Vector-set pin, directory and group/case IDs plus algorithm, parameter set, operation and exact implementation version. | Independent expected result, deliberate mismatch and unavailable coverage for each selected algorithm. | Candidate adapters and vector provenance below; no bundled vector data. A vector result is neither a TLS result nor certification. |

### Consumer schema and validator pins

- **T07 SARIF:** OASIS SARIF 2.1.0 Draft 7, `sarif-schema-2.1.0.json` SHA-256 `ad6db49878699b091f3eeb765b6e29e92a34bad4da88664d000c923b549c3a25`. Validate the interchange schema and separately target GitHub's subset for rule descriptors, fingerprints and review locations. [OASIS schema](https://docs.oasis-open.org/sarif/sarif/v2.1.0/os/schemas/sarif-schema-2.1.0.json) · [GitHub SARIF support](https://docs.github.com/en/code-security/reference/code-scanning/sarif-files/sarif-support)
- **T09 CBOM:** CycloneDX 1.6 JSON Draft 7, tag `1.6.2`, commit `e833d732337dd33aceb45ff1991f896796f1e5e7`. `bom-1.6.schema.json` SHA-256 `18f57f7482593bad9f21b4feed09084640cbeff419d62ad5090c5ceccca5b37d` (Apache-2.0). Optional relative references in the same tree: `spdx.schema.json`, SHA-256 `c41917196639055e9f9670811bac23ef777732144f3ff5a2f39686f61580dbe6` (version `1.0-3.24.0` notice); `jsf-0.82.schema.json`, SHA-256 `8bae002c25e723db7ee1f26afde680ae1a2b1a8f6b4b4b0fd65dc3becb090aae` (Apache-2.0 declaration). The baseline control did not exercise the optional signature or license-ID branches. [Pinned BOM schema](https://github.com/CycloneDX/specification/blob/e833d732337dd33aceb45ff1991f896796f1e5e7/schema/bom-1.6.schema.json) · [Pinned schema tree](https://github.com/CycloneDX/specification/tree/e833d732337dd33aceb45ff1991f896796f1e5e7/schema)

The existing external Ubuntu `python3-jsonschema=4.10.3-2ubuntu1` (jsonschema 4.10.3, MIT; system Python 3.12.3, `Draft7Validator`) validated both exact public schemas and synthetic positive/negative controls offline after retrieval, with remote references disabled. The direct CycloneDX schema URL returned 403 from WSL; retrieval at the official Git pin succeeded. This was scratch-only, with no output uploaded. No schema bytes ship and no validator dependency is added to the single project editing `.venv`.

### Source and configuration fixtures

- **T10–T12 code:** For each language, use a positive, unrelated look-alike, and unresolved case respectively: Python `hashlib.sha256` / app-local `sha256` / variable passed to `hashlib.new`; JS/TS `createHash` imported from `node:crypto` with a literal / app-local `createHash` / computed algorithm; Go `crypto/sha256.Sum256` / local `Sum256` / configured `crypto.Hash`; Java `java.security.MessageDigest` with a literal / app-local class / computed algorithm; C/C++ OpenSSL EVP with an explicit SHA-256 selection / unrelated same-named helper / unresolved function pointer; Rust `sha2::Sha256` / unrelated local type / unresolved selection behind a trait or macro. Add a legacy hash used as a non-security checksum versus authentication. No compilation or execution of scanned code.
- **T13–T14 configuration:** Pair a literal and an unresolved reference for each surface: Terraform/OpenTofu encryption properties, cloud KMS key identifiers, Kubernetes Ingress TLS secret references, cert-manager issuer configuration, Istio Gateway TLS mode and artifact-signing key references. Preserve resource/property locations, trace representable assets to CBOM, and keep offline cloud templates and NGINX drift controls distinct.

### Protocol and capture boundaries

- **T15 SSH:** Verify the exchange against a provisioned host key for the explicitly configured target; record offer, selection, completed exchange and trust separately. No trust on first use, user authentication or session command. OpenSSH 9.6p1 was observed but is not accepted as a required tool under the license policy. Use scoped native code or an owned fixture unless an alternative is approved. [RFC 4253](https://www.rfc-editor.org/rfc/rfc4253)
- **T16 mail:** First scope is SMTP and IMAP `STARTTLS` and POP3 `STLS`, with strict CA and hostname verification. No implicit TLS mode, plaintext fallback or credentials. [RFC 8314](https://www.rfc-editor.org/rfc/rfc8314) · [SMTP upgrade](https://www.rfc-editor.org/rfc/rfc3207) · [IMAP upgrade](https://www.rfc-editor.org/rfc/rfc9051) · [POP3 upgrade](https://www.rfc-editor.org/rfc/rfc2595)
- **T17 PostgreSQL:** PostgreSQL 17 `SSLRequest`, followed by TLS only on acceptance and with strict CA and hostname verification. Stop before startup, authentication or queries. [PostgreSQL 17 protocol flow](https://www.postgresql.org/docs/17/protocol-flow.html)
- **T18 capture:** Classic PCAP with Ethernet, IPv4/IPv6 and TCP only. Bound to 16 MiB per file, 65,535 bytes per packet, 256 flows, 64 KiB reassembly per flow direction and 4 MiB aggregate reassembly. Preserve available flow evidence without upgrading partial, truncated, unsupported or over-limit data into a completed negotiation. [Classic PCAP format](https://datatracker.ietf.org/doc/draft-ietf-opsawg-pcap/09/) · [IANA PCAP registry](https://www.iana.org/assignments/pcap)

### Vector and implementation pins

T20/T21 reference ACVP-Server commit `c719d09ba78c58c8a2083f0967c23fafb2e088bc`, under `gen-val/json-files`: `ML-KEM-encapDecap-FIPS203`, `ML-DSA-sigVer-FIPS204`, and `SLH-DSA-sigVer-FIPS205`. Preserve vector provenance from `prompt.json`, `expectedResults.json` and `internalProjection.json` metadata. The README asks for NIST acknowledgment and notice retention; review exact external test inputs and any redistribution before use. No vector blobs were imported. [Pinned vector tree](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files)

The installed `cryptography==51.0.1` Apache-2.0 candidate exposes ML-KEM-768 decapsulation from seed and ML-DSA-65 public verification; API availability was inspected, not a known-answer test. For T21 SLH-DSA verification, OpenSSL 3.5 is a separately reviewed candidate, not an installed control: the system CLI is 3.0.13 and the inspected `cryptography` API lacks SLH-DSA. T21 needs an exact approved executable before claiming SLH-DSA execution. [OpenSSL 3.5 SLH-DSA documentation](https://docs.openssl.org/3.5/man7/EVP_PKEY-SLH-DSA/)

## Implementation and distribution licenses

Keep original PQ-TLS code under MIT. Get owner approval before adding dependencies, changing an incompatible contract or redistributing external artifacts. The default for third-party additions is MIT or Apache-2.0, including optional adapters and their required tools. The release manifest records owner-approved exceptions for exact versions. Record the chosen license for dual-licensed software. For each candidate, review the exact files and versions, their transitive dependencies and the final wheel or container payload. Record copyright, license and applicable notice files. Mark modifications where required. Keep unknown terms pending and choose an eligible alternative or implement the capability in PQ-TLS when a candidate falls outside the policy. [Project license](../LICENSE)

On 2026-12-06 the owner approved MkDocs (BSD-2-Clause) with Material for MkDocs (MIT) for building the HTML documentation only. The exact pinned build closure and each package's terms are listed in the [documentation build requirements](mkdocs/requirements.txt). These tools are not part of the wheel or the release set. During a build, Material's privacy plugin copies the MIT-licensed iframe-worker shim (1.0.4 when checked) from unpkg.com into the site, so search works offline and the pages load nothing from other hosts. The site's artwork, language picker and Quick help script are written for this project. The flag icons are plain geometric drawings of national flags. None of these files carries third-party licence terms.

**Public repository contents, 2026-12-07.** Before the repository was made public, the owner decided to remove the prebuilt collector binary and to keep the PDFs unchanged. The archived wheels also stay as they are.

- **Prebuilt collector binary:** removed. Its compiler, standard-library and linked-component notices were never audited. Users build the collector from source with `cargo build --release --locked`, which needs no third-party crates.
- **The 161 edition and report PDFs:** kept unchanged. They embed subsets of Noto Sans (SIL Open Font License 1.1) and DejaVu Sans and Sans Mono (Bitstream Vera-derived license); both licenses permit embedding fonts in documents. A few report PDFs name Helvetica, a standard PDF font that is referenced rather than embedded.
- **The 24 Persian and Turkish edition PDFs, added on 2026-12-10:** they embed subsets of the same families, Noto Sans and DejaVu Sans and Sans Mono, and the 12 Persian PDFs also embed subsets of Noto Sans Arabic (SIL Open Font License 1.1). None references Helvetica.
- **The archived 0.8.0, 0.9.0 and 0.9.1 wheels:** unchanged. They contain only the `pytest_pqtls` package and its metadata, which are PQ-TLS's own MIT-licensed code. The 0.8.0 metadata predates license fields.

Build the narrow repository-owned interfaces in the matrix; do not adopt these comparators now. The versions and terms below were previously documented from metadata and documentation. This review could not reopen the pinned upstream tree or raw licenses through browser search, and the approved Ubuntu environment has no Node command or installation permission. No shared-fixture comparator ran. Any later comparison uses the same orders scan and mapping, the T10–T12 true/unrelated/uncertain code fixtures, the T13–T14 literal/unresolved configuration fixtures, and the T15–T17 owned or recorded protocol cases with the same trust expectations. Compare coverage, locations and evidence classes; neither missing results nor static offers count as verification.

| Candidate | Pin and previously documented terms | Runtime and maintenance implications |
|---|---|---|
| [PostQuant](https://github.com/postquantdev/postquant) · REQ-01, REQ-03, REQ-04 | 0.7.0 at `4dc61b7965198e460a8e01c91e04b5c503fd4a2f`, previously documented MIT. [Pinned source](https://github.com/postquantdev/postquant/tree/4dc61b7965198e460a8e01c91e04b5c503fd4a2f) | Node 18+ declared; package lists chalk, commander and web-tree-sitter and includes grammar artifacts. |
| [QuantaKrypto pqc-tools](https://github.com/quantakrypto/pqc-tools) · REQ-01 through REQ-06, REQ-08, REQ-09 | Core, qProbe, MCP and Sieve 0.12.0, with Action metadata at `6a81b5537eaedf61f259334b4e430e580c35942c`. Previously documented as generally Apache-2.0 with CC0-1.0 exceptions. [Pinned source](https://github.com/quantakrypto/pqc-tools/tree/6a81b5537eaedf61f259334b4e430e580c35942c) · [REUSE declarations](https://github.com/quantakrypto/pqc-tools/blob/main/REUSE.toml) | Packages declare Node 20+; Action declares Node 24. Exact dependencies, grammar artifacts, provider adapters and vectors are not approved. [qProbe documentation](https://github.com/quantakrypto/pqc-tools/blob/main/packages/qprobe/README.md) |
| [CipherIQ pqc-flow](https://github.com/CipherIQ/pqc-flow#license) · REQ-07 | GPL-3.0-or-later at the previously reviewed pin. [Source snapshot](https://github.com/CipherIQ/pqc-flow/tree/959913124d69f6b98910dafe462c267f3093b4cf) | Prior art only. No code, executable or other artifacts adopted. |

The 0.10.0 payload audit verified the core wheel, scoped CI and showcase files, and exact dependency closures. The release manifest and original notices record the selected terms and approved exceptions for those artifacts. [Verified release inventory](milestones/m02f2dc0b/release-inventory.md#phase-2-verified-replacement-candidate)

- The opt-in showcase supplies PQ-TLS dashboard and provisioning configuration. Compose references upstream `grafana/grafana:13.3.0`. The upstream image carries its original notices and is available under AGPL-3.0-only by default with component-specific terms. [Showcase guide](../pytest-pqtls/visibility/README.md) · [Grafana v13.3.0 source](https://github.com/grafana/grafana/tree/v13.3.0) · [Grafana license](https://github.com/grafana/grafana/blob/v13.3.0/LICENSE) · [Grafana component terms](https://github.com/grafana/grafana/blob/v13.3.0/LICENSING.md)
- Core `pqtls-report` and GitLab's reporting opt-in produce HTML and JSON. ReportLab 4.x belonged to the historical PDF renderer. [Visibility guide](../pytest-pqtls/visibility/README.md) · [Historical ReportLab metadata](https://pypi.org/project/reportlab/4.4.10/)

The optional archived `pytest_pqtls-0.8.0` wheel (SHA-256 `d0bd53619a941c110ddd6663fb47deb50b1e60c7741ea51e82b8071461da631a`) had no license or notice entries and no license metadata in the inspected artifact. The approved historical comparison is complete and its debt is cleared. Further execution or redistribution requires a separate disposition for the exact archive and its terms. [Completed comparison](test-debt-backlog.md)

A future source export, container or bundled runtime needs an audit of its exact payload, dependency terms, provenance and notices. [Development queue](development-queue.md)
