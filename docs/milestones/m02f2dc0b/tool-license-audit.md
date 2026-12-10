# Build, test and feature-tool license audit

> **About this public repository.** The public history starts from a snapshot taken on 2026-12-07. The commits, branches, pull requests and `.temp/` receipts named in these records belong to the earlier private development history and are not published here. The status below is the Phase 1 position on 5 December 2026. The final dispositions are in [P2-T06 exact-candidate dispositions](#p2-t06-exact-candidate-dispositions).

**m02f2dc0b-P1-T25 · 2026-12-05 · Release readiness blocked.** This Phase 1 inventory applies the [owner's MIT-or-Apache-2.0 policy](todo.md#decisions) to direct, transitive, optional, build, test and required feature dependencies, including required host tools. Exceptions apply only to the approved version, terms and use. The visibility showcase remains separate and opt-in. The existing `[test]` environment and all regression coverage stay in place. No substitutions or new exceptions are proposed.

## Candidate and evidence boundary

The candidate [source metadata](../../../pytest-pqtls/pyproject.toml) declares MIT `pytest-pqtls` 0.9.1, Python `>=3.10`, runtime roots `pytest>=8` and `trustme>=1.2,<2`, and only the `[test]` extra. That metadata and the T24 diagnostic wheel supersede the older editable metadata that still lists `reports`. The supported reporter produces HTML and JSON. ReportLab and PDF rendering belong to the historical record, and the historical PDFs, wheels and renderer evidence remain unchanged.

The [T24 runtime audit](runtime-license-audit.json) and [Python 3.10 checkpoint](todo.md#t24-python-310-verification-checkpoint-2026-12-05) record shared runtime artifacts and their exact exceptions. The core-exclusion control passed for the T24 diagnostic wheel `pytest_pqtls-0.9.1-py3-none-any.whl` (SHA-256 `70ffedae192e39f4670a2ac7de366a8da7ed534a14ad5c94859ed94b0c031755`). Inspection of `METADATA` and `RECORD` confirmed the MIT metadata, `pytest` and `trustme` runtime roots, `[test]` as the sole extra, and 39 entries limited to owned package and `.dist-info` files. Grafana, ReportLab, historical PDFs and repository auxiliaries were absent. This pass covers only the diagnostic wheel.

The owner approved external WSL CPython 3.15.0rc2 and original Windows CPython 3.15.0rc3 as validation hosts only. Windows CPython 3.10.18 was scratch-validation only. P1-T26 records the release recipe and proposed artifacts. P2-T02 requires a selected backend and interpreter and tests the actual wheel. P2-T06 audits exact payloads, including any source archives, native components and profile closures. Publication needs separate owner approval.

## `[test]` graph and exact wheels

The coordinator's `test-graph.json` records Linux/WSL2 x86_64, CPython 3.15.0rc2 (`python_version == "3.15"`), and ten installed core versions matching T24's WSL inventory. The table shows the active test-root and transitive edges. T24 remains the record for shared core artifacts and their exceptions.

| Parent | Required edge | Observed resolution |
|---|---|---|
| `pytest-pqtls[test]` | `httpx>=0.27,<1`; `pytest-xdist>=3,<4` | `httpx==0.29.0`; `pytest-xdist==3.8.0` |
| `httpx==0.29.0` | `anyio`; `certifi`; `httpcore==1.*`; `idna` | `anyio==4.16.0`; `certifi==2026.11.20`; `httpcore==1.0.9`; shared `idna==3.21` |
| `httpcore==1.0.9` | `certifi`; `h11>=0.16` | `certifi==2026.11.20`; `h11==0.16.0` |
| `anyio==4.16.0` | `idna>=2.8` | shared `idna==3.21` |
| `pytest-xdist==3.8.0` | `execnet>=2.1`; `pytest>=7.0.0` | `execnet==2.1.2`; shared `pytest==9.2.0` |

`certifi`, `execnet` and `h11` have no selected child requirements here. Upstream extras, including SOCKS/proxy, HTTP/2, Trio and xdist's `psutil`, were inactive. AnyIO's `exceptiongroup>=1.0.2; python_version < "3.11"` and `typing_extensions>=4.16.0; python_version < "3.15"` are inactive on the observed host. Both apply if `[test]` is resolved for Python 3.10. From 3.11 through 3.14 only the latter applies. T24's exact approvals for `exceptiongroup==1.3.2` (full MIT **and** PSF-2.0 notice) and `typing-extensions==4.16.0` (PSF-2.0) cover Python 3.10 **core** only. The seven wheels carry universal tags, while the observed dependency resolution covers WSL only. **P2-T06** must verify isolated, hashed core and `[test]` closures for each supported profile, including marker edges, exact terms and notices, before any cross-target readiness claim.

The coordinator matched all seven wheel SHA-256 values to the published PyPI artifacts, checked each complete internal `RECORD` and reconciled the selected requirements with the installed graph. The notices were retained in scratch. The table transcribes `test-wheel-audit.json` (receipt SHA-256 `ff6fb5dc8aac3733a76d84a37867fb71e3672a594857602fb3341f7c9c9b5c93`), which also records the PyPI JSON and download URLs. This audit relies on those saved digests. The evidence matches the installed requirement graph and identifies the inspected archives separately.

| Exact wheel | Wheel SHA-256 | Selected or observed terms and disposition | Exact wheel notice path and SHA-256 |
|---|---|---|---|
| `anyio-4.16.0-py3-none-any.whl` | `c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026` | MIT (eligible) | `anyio-4.16.0.dist-info/licenses/LICENSE` · `5361ac9dc58f2ef5fd2e9b09c68297c17f04950909bbc8023bdb82eacf22c2b0` |
| `execnet-2.1.2-py3-none-any.whl` | `67fba928dd5a544b783f6056f449e5e3931a5c378b128bc18501f7ea79e296ec` | MIT (eligible) | `execnet-2.1.2.dist-info/licenses/LICENSE` · `e89eed1074d3a943198ba139b80844f5b445b860bba74a8aeadc0610566164ea` |
| `h11-0.16.0-py3-none-any.whl` | `63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86` | MIT from the license text and classifier. `License-Expression` is null. | `h11-0.16.0.dist-info/licenses/LICENSE.txt` · `37db5bb85926db28a427a25867f10b1232003aea1be69ccb851138adb8e6f361` |
| `pytest_xdist-3.8.0-py3-none-any.whl` | `202ca578cfeb7370784a8c33d6d05bc6e13b4f25b5053c30a152269fd10f0b88` | MIT (eligible) | `pytest_xdist-3.8.0.dist-info/licenses/LICENSE` · `36c15bf831b218a24d122e3b30256b3e1ca285716c24937fe6d8475074ee9032` |
| `httpx-0.29.0-py3-none-any.whl` | `6734dcf742ced6e8018e45d3f9f7728975b6b3e1085a24f3e2c056069d858bd1` | BSD-3-Clause (**blocked**) | `httpx-0.29.0.dist-info/licenses/LICENSE.md` · `4ec59d544f12b5f539a3a716fd321ac58ccd8030b465221f2c880200cdf28d8d` |
| `httpcore-1.0.9-py3-none-any.whl` | `2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55` | BSD-3-Clause (**blocked**) | `httpcore-1.0.9.dist-info/licenses/LICENSE.md` · `fdcb59154c74cbaba16a11242f7740bea9f23d6feb5547917d8c5f94a80392a5` |
| `certifi-2026.11.20-py3-none-any.whl` | `7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f` | MPL-2.0 per notice and metadata (**blocked**), with the CA payload below. `License-Expression` is null. | `certifi-2026.11.20.dist-info/licenses/LICENSE` · `e93716da6b9c0d5a4a1df60fe695b370f0695603d21f6f83f053e42cfc10caf7` |

The CA bundle member `certifi/cacert.pem` is 223,646 bytes (SHA-256 `bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1`). Redistribution of those bytes remains outside this audit. HTTPX, HTTPCore and certifi are required **test-only** dependencies outside T24. **P1-T26 / P2-T06** carry all three conflicts into the release inventory. The verification graph and publication remain blocked until the owner dispositions are recorded and the exact graph and notices pass the license gate.

## Release build and validation tools

| Tool or input | Evidence and scope | Blocker and responsible gate |
|---|---|---|
| Python backend | `setuptools.build_meta` requires `setuptools>=77.0.3`, which was absent from the verification environment. T24's diagnostic build used scratch-only `setuptools==84.2.1` (wheel SHA-256 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`). The [T24 checkpoint](todo.md#t24-python-310-verification-checkpoint-2026-12-05) records 17 preserved license and notice files. The top-level MIT license and vendored MPL-2.0, LGPL-3 and BSD-3-Clause terms have separate scopes. | The release backend and its pinned closure are open. **P1-T26 / P2-T02** require a vetted, owner-approved backend before the final build. **P2-T06** verifies actual archives, vendored components and notices. |
| Python bootstrap, build frontend and install | `pip==26.2.1` and `uv==0.12.21` were observed in WSL. The milestone uses pip for the staged build and install, with Git and `tar` for the scratch source snapshot. It selects no separate `build` or `wheel` frontend. The Git snapshot is a scratch input. | Bootstrap and frontend artifacts, embedded dependencies, notices and the exact `tar` build remain unqualified. **P1-T26 / P2-T02 / P2-T06** review the tools selected for a reproducible, compliant build and installation. Audit any proposed sdist, container or public/automatic source archive separately. |
| Local GNU/platform tools | The WSL Ubuntu receipt records Bash `5.2.21-2ubuntu4`, grep `3.11-4build1`, coreutils `9.4-3ubuntu6.3`, and Git `1:2.43.0-1ubuntu7.4`. It retains hashes of `/usr/share/doc/{bash,grep,coreutils,git}/copyright`, including GPL and other nondefault terms. This identifies distro package notices. The diagnostic wheel excludes these host tools. | Host tools require individual dispositions, and hosted tool selection remains open. **P1-T26 / P2-T01 / P2-T02 / P2-T04** record and disposition the tools used in local and hosted procedures. **P2-T06** checks the selected artifacts, exact terms, notices and scope. |

## CI consumer paths

- **GitHub.** The repository-owned MIT [composite](../../../.github/actions/pqtls-pr-check/action.yml) (source SHA-256 `a585f1f4b73ca20213111699bc37b203f5c084b1171b22ecfe325d458be5cd4e`) uses Bash, grep and caller-supplied trusted Python with the reviewed PQ-TLS install. It has no nested `uses`. The outputs are a verdict and a local SARIF path. The caller's checkout, SARIF upload and artifact fallback actions still need immutable revisions. The runner image, interpreter and tools, any caller-side GitHub CLI (`gh`), and code-scanning entitlement and permissions remain open. T08 used external system PyYAML to read the composite in a local control. **P2-T04** records and approves the actual caller stack and disposable repo permissions, verifies hosted behavior and fallback separately, and supports an upload claim only when exercised with entitlement. **P2-T06** audits the selected actions, runner tools and transitive terms before reusable CI clearance.
- **GitLab.** The owned MIT [template](../../../pytest-pqtls/ci/gitlab-pqtls.yml) (source SHA-256 `1e5db42d4333d25db24a26a48af2af1fe4fed77e24949c0207ccb748762c8a9c`) expects a shell, coreutils and an installed `pqtls-check` on the hybrid-capable Python runtime. `PQTLS_REPORTS=1` invokes the installed `pqtls-report` for HTML and JSON. Only timestamp conversion in that branch calls `python` directly. The optional `PQTLS_PUSHGATEWAY` branch calls `curl`. WSL's curl `8.5.0-2ubuntu10.16` is a host observation with multiple terms in its Ubuntu copyright receipt. Its hosted binary and linked closure, the Pushgateway service version and the runner artifact remain open. T22 evidence covers local stub controls only. **P2-T04** verifies default and optional reporting on the installed wheel and qualifies the chosen runner and tools. Optional publishing requires exact curl and service provenance and approved validation. **P2-T06** audits terms and notices for the supported CI profile. Historical template copies stay outside this determination unless selected for release.

## Collector, NGINX, OpenSSL and Prometheus

| Surface | Evidence and boundary | Blocker and responsible gate |
|---|---|---|
| Rust collector | The [manifest](../../../pytest-pqtls/collector/Cargo.toml) declares MIT `pqtls-collector` 0.8.0 (`publish = false`). The [version-3 lockfile](../../../pytest-pqtls/collector/Cargo.lock) (SHA-256 `337d6f1c8ebea3d482adf06eb01a55615af751aed9cf1fdb6428bf68008d8eb6`) lists only the owned package and no registry crates. Cargo/rustc 1.99.1 were observed. The archived Linux x86-64 `pytest-pqtls/bin/linux-x86_64/pqtls-collector` has receipt SHA-256 `d7a0e58f612a8818c7f650f347fa2b575cd4eb037907a095f94c03fb15bae3a4`. | The compiler, linker, Rust standard library, system and embedded components, compiled notices and final binary remain open. **P2-T01** runs the locked offline Rust gate on a qualified toolchain. **P2-T03** tests the verified unchanged archive on Linux x86-64 or an audited candidate build if source or target changes. **P2-T06** audits the exact toolchain, linked artifacts and notices before accepting a binary as a publishable asset. |
| NGINX | NGINX was absent on the observed WSL tool path. Its [upstream BSD notice](https://nginx.org/LICENSE) describes source terms. The executable, Lua or other modules, and linked TLS remain unqualified. | **P2-T03** selects and dispositions a pinned, group-aware build and its required modules and libraries. It confirms exact versions, hashes, group support and notices before policy, drift and collector loopback claims. **P2-T06** reviews required and distributed artifacts and native terms under the owner policy. |
| System OpenSSL CLI | `/usr/bin/openssl` reported 3.0.13 (library 3.0.13), distro package `3.0.13-0ubuntu3.16`. The Ubuntu notice includes Apache-2.0 and Artistic/GPL entries. The separate OpenSSL observations are the 3.5.9 TLS library reported by the T24 CPython hosts, the `cryptography` native backend and the standalone 3.5.9 scratch reference. | **P2-T03** verifies the selected CLI, linkage and required capability for local integration. **P2-T06** verifies exact terms and notices for the selected executable and native components. The system version establishes neither group support nor interpreter approval. |
| Prometheus rule validation | `promtool` was absent on the observed WSL path. The milestone requires both the monitoring and collector rule suites. The exact rule validator is still unselected. | **P2-T01** qualifies the validator and runs both suites before a rule validation claim. **P2-T06** records exact terms, notices and embedded components where applicable. Showcase queries and live behavior belong to **P2-T05**. |

## External schema and YAML validation

The [maintained schema and validator pins](../../capability-requirements.md#consumer-schema-and-validator-pins) specify OASIS SARIF 2.1.0 Draft 7 (`sarif-schema-2.1.0.json`, SHA-256 `ad6db49878699b091f3eeb765b6e29e92a34bad4da88664d000c923b549c3a25`) and CycloneDX 1.6 Draft 7 (tag `1.6.2`, commit `e833d732337dd33aceb45ff1991f896796f1e5e7`, `bom-1.6.schema.json` SHA-256 `18f57f7482593bad9f21b4feed09084640cbeff419d62ad5090c5ceccca5b37d`, Apache-2.0). The same record pins the optional `spdx.schema.json` (version `1.0-3.24.0` notice) and `jsf-0.82.schema.json` (Apache-2.0 declaration). The prior offline controls used `Draft7Validator` with remote references disabled and left the optional license-ID and signature branches unexercised.

The read-only `schema-validator-provenance.txt` and `yaml-validator-provenance.txt` receipts distinguish upstream module terms, Ubuntu package notices and host linkage. The observed validators are external to the project `.venv` and core payload. The `format` and `format-nongpl` schema extras were inactive.

| Observed package | Terms and dependency evidence |
|---|---|
| `python3-jsonschema` `4.10.3-2ubuntu1` | Upstream jsonschema 4.10.3 is MIT. The Ubuntu package copyright notice lists MIT and GPL-2+. The GPL-2+ entry belongs to the package notice. Under system CPython 3.12.3 the active direct runtime requirements were `attrs>=17.4.0` and `pyrsistent!=0.17.0,!=0.17.1,!=0.17.2,>=0.14.0`. |
| `python3-attr` `23.2.0-2` | The attrs license text is MIT/Expat. |
| `python3-pyrsistent` `0.20.0-1build2` | Upstream pyrsistent declares MIT. The Ubuntu copyright notice has MIT and BSD-3-Clause tags. The package's `libc6` linkage requirement belongs to host provenance. |
| `python3-yaml` `6.0.1-2build2` | The PyYAML 6.0.1 module is MIT. LibYAML was enabled in the observed system profile. T08 used external PyYAML to parse the composite. |
| `libyaml-0-2` `0.2.5-1build1` | The linked system LibYAML package carries an Expat/permissive notice. `libc6` and the system CPython linkage still require host qualification for this YAML profile. |

The receipts identify default MIT module terms and nondefault GPL-2+ and BSD-3-Clause package notice entries. Release-validation approval remains open. **P2-T01 / P2-T06** retain the pins and qualify the exact selected package artifacts, notices, transitive and native components, and CPython and `libc6` host provenance before relying on a repeatable release-validation profile. Redistribution and optional coverage are separate reviews. **P2-T04** verifies GitHub's SARIF subset and upload behavior separately from the local schema pass.

## Historical inputs

- **NIST ACVP and the T20/T21 reference.** The [owner decisions](todo.md#decisions) limit use of `prompt.json`, `expectedResults.json` and `internalProjection.json` from each of `gen-val/json-files/{ML-KEM-encapDecap-FIPS203,ML-DSA-sigVer-FIPS204,SLH-DSA-sigVer-FIPS205}` to the approved local checks at ACVP-Server commit `c719d09ba78c58c8a2083f0967c23fafb2e088bc`. The NIST README acknowledgment and notice were retained (T21 `NIST-ACVP-README.md` SHA-256 `46e2f346d7ba4755427bd34dac35b091567ebc6778838ab839565d5724525e39`). The input ledgers and run records are listed below.
    - The [T24 record](runtime-license-audit.json) identifies the official OpenSSL 3.5.9 source archive (SHA-256 `603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a`) and its Apache-2.0 `LICENSE.txt` (SHA-256 `7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a`). T20 pinned the scratch `build/apps/openssl` at SHA-256 `59ce9f4f7d394b1c7104800dea1c1fceb2ee599029ab7ef59daf6ff54c90d5ee`, and T21 reused it. The source notice resolves source terms only. The compiled artifact and its linkage remain unqualified for release.
    - The historical evidence covers ML-KEM-768 `42/5/86` and `42/5/88`, ML-DSA-44 `42/8/107` and SLH-DSA-SHA2-128s `53/31/427` only. It supports claims about those vector controls. Certification, release-tool approval and new execution remain outside the scope. **P2-T01 / P2-T07** reconcile integrated coverage with the exact input and authorization boundaries. **P2-T06** excludes the vectors and scratch binary from the publish set. Any proposed use outside the approved scope needs separate owner disposition and exact notice and linkage review.
- **Historical cloud comparator.** The inspected `examples/cloud/vendor/pytest_pqtls-0.8.0-py3-none-any.whl` (SHA-256 `d0bd53619a941c110ddd6663fb47deb50b1e60c7741ea51e82b8071461da631a`) lacks license metadata and notices. The owner authorized exactly two historical scratch loopback controls. Further execution, ReportLab installation and redistribution are outside that approval. **P2-T03** requires separate owner authorization for the historical operand and the verified P2-T02 installed overlay before the [side-by-side comparison](../../test-debt-backlog.md). **P2-T06** keeps the archive and historical report assets separate from the release inventory. Release use of the archived wheel remains blocked.

## Separate opt-in visibility showcase

The [Compose configuration](../../../pytest-pqtls/visibility/compose.yaml) has observed **file** SHA-256 `4511f8338ccc7ebec2361e68c8c15efab0394f7ef8c266e586c08b1facaeb49d`. The configuration selects upstream tags. Image manifest and layer digests remain unverified.

| Configured image | Upstream source terms only |
|---|---|
| `grafana/grafana:13.3.0` OSS | Default AGPL-3.0-only with component-specific exceptions and original notices ([tagged LICENSE](https://github.com/grafana/grafana/blob/v13.3.0/LICENSE), [LICENSING.md](https://github.com/grafana/grafana/blob/v13.3.0/LICENSING.md)). |
| `prom/prometheus:v3.5.0` | Apache-2.0 ([tagged LICENSE](https://github.com/prometheus/prometheus/blob/v3.5.0/LICENSE)). |
| `prom/node-exporter:v1.9.1` | Apache-2.0 ([tagged LICENSE](https://github.com/prometheus/node_exporter/blob/v1.9.1/LICENSE)). |

The showcase is isolated from the core wheel and any proposed core image. Compose points to upstream images and establishes only the references and configuration. Image pulls, layers, binaries, operations, rendering and accessibility are outside the evidence here. **P2-T05** qualifies Docker/Compose and the browser and assistive tools on the authorized host, records exact image digests and platforms, verifies the loopback setup, and collects actual showcase and accessibility evidence. **P2-T06** verifies the Grafana license label and exclusion from exact core payloads and audits any proposed image distribution separately, including layer and third-party terms and notices.

## Evidence locations

- **T25 scratch receipts** in `.temp/m02f2dc0b/artifacts/t25-tool-audit.6FQt2s/`
    - `test-graph.json` for installed edges and the marker environment.
    - `test-wheel-audit.json` for exact wheel and notice identities.
    - `host-and-source-provenance.txt` for Ubuntu notice hashes and source and collector digests.
    - `tracked-release-tool-paths.txt` for tracked CI, collector and showcase paths.
    - `schema-validator-provenance.txt` and `yaml-validator-provenance.txt` for the measured system validator packages, notice hashes and host requirements.
    - `core-exclusion-control.txt` for the verified diagnostic-wheel exclusion pass.
- **Prior validation and historical input receipts** in `.temp/m02f2dc0b/test-evidence/`
    - `m02f2dc0b-P1-T07-oasis-and-consumer-validation.txt` and `m02f2dc0b-P1-T09-formal-schema.txt` for the local SARIF and CycloneDX controls.
    - `m02f2dc0b-P1-T08-action-control.txt` for the local composite control that used system PyYAML.
    - `m02f2dc0b-P1-T20-approved-input-sha256.txt` and `m02f2dc0b-P1-T21-approved-input-sha256.txt` for the approved historical input ledgers.
    - `m02f2dc0b-P1-T20-openssl-source.txt` and `m02f2dc0b-P1-T20-openssl-build.txt` for the historical scratch reference.
- **Maintained records** include the [T24 runtime audit](runtime-license-audit.json), [owner decisions](todo.md#decisions), [milestone run records](todo.md#9-living-logs), [Phase 2 gates](todo.md#m02f2dc0b-p2--test--review) and [consumer schema and validator pins](../../capability-requirements.md#consumer-schema-and-validator-pins).

## P2-T06 exact-candidate dispositions

The [Phase 2 checkpoint](todo.md#p2-t06-exact-artifact-and-license-audit) and qualified manifest (local receipt `.temp/m02f2dc0b/test-evidence/p2-t06-codex.oWBUZm/review-output-qualified/release-manifest.json`) supersede earlier diagnostic-only states for the exact external build backend, approved test wheels and embedded OpenSSL, libffi and Rust components. Original notices and hash receipts accompany the exact candidate. The owner approved external CPython for the stated WSL tests, and Windows remains an offline validation lane. The published asset decision is separate.

The qualified NGINX/OpenSSL/PCRE2 and promtool toolset and the installed collector archive have local validation receipts. System packages, hosted runner actions and images were used as external validation inputs or upstream references. Exact versions and scopes support those observed checks. They do not form a portable bundled runner, compiler, NGINX deployment or Grafana distribution. The owned GitHub composite and GitLab YAML are the CI files under review. Hosted automatic PR triggering and code-scanning upload remain unverified. The approved Grafana scope references the upstream image with its own terms.
