# PQ-TLS local setup and development-team handoff

> **About this public repository.** This is the note that handed the 0.9.1 archive to a coding agent for local setup, kept as a record. It is addressed to the maintainer and to that agent. The two input archives are not published here; their SHA-256 values identify them. The public history starts from a snapshot taken on 2026-12-07.

**For the maintainer:** Put this file and both ZIPs named below into one folder. Open your coding agent in the intended project workspace and tell it, **“Read PQTLS-AGENT-HANDOFF.md and carry out the local onboarding through the handoff checklist. Preserve my existing work.”** The agent can handle the rest of the local setup.

**For the first agent:** You own local onboarding. Assemble one repository, establish a reproducible baseline, make the Markdown and PDF policy discoverable, and leave the next developers a prioritized queue with evidence and the capability requirements specified in section 6. Perform the steps on this machine. Record the commands that actually ran and the results they produced. This assignment covers repository setup and local validation. A cloud deployment is a later task with its own account, budget and target environment.

**Rehearsal evidence.** The appendix was executed against these exact downloads in a fresh Linux directory. Both manifests verified, the nested cloud validator passed all four groups, the sample scan found the expected three findings, and every one of the 161 PDF files matched its original bytes. Repeat the checks on the target machine and record its own results.

## 1. Identify the inputs and destination

| Input | Purpose |
|---|---|
| `pqtls-0.9.1-complete-accessibility.zip`, SHA-256 `eff73f1aad31f3e94203b2e1f77800de1a372145e7dcb9a8dee14cfd043f6e49` | Main project including ACCESSIBILITY.md, the 0.9.1 wheel, code, tests, historical evidence and documentation. |
| `pqtls-cloud-examples.zip`, SHA-256 `b269202b7d5aa9a2dd5fd863f6510f1c6c9d8c97caafffe5cd86167000a796dd` | AWS, GCP and Azure templates, offline validator, local demo, sample reports and a pinned 0.8.0 wheel. |

Start by checking the current directory and Git status. Use an existing PQ-TLS checkout if it is clearly the intended project. Preserve its remote, branch history and local edits. When starting fresh, use the requested workspace and initialize Git locally if it has no repository. A remote or a cloud login is unnecessary for onboarding.

## 2. Assemble one repository

The main archive’s **contents** belong at the repository root. The cloud archive’s **contents** belong at **`examples/cloud/`** in that same repository. Strip the outer ZIP folder in both cases. Keep `pytest-pqtls/examples/` for the toolkit’s application and fixture examples. Preserve hidden agent folders, the Rust collector’s executable bit on Unix, the cloud sample provenance and the cloud package’s original vendored wheel.

| Expected path from the root | What it confirms |
|---|---|
| `README.md`, `AGENTS.md`, `ACCESSIBILITY.md`, `LICENSE` | Main release is at the correct depth. |
| `pytest-pqtls/pyproject.toml`, `pytest-pqtls/dist/pytest_pqtls-0.9.1-py3-none-any.whl` | The current application package and its installable wheel are present. |
| `examples/cloud/README.md`, `examples/cloud/validate_examples.py` | The cloud companion is part of the repository, one level below `examples/`. |
| `examples/cloud/aws/`, `examples/cloud/gcp/`, `examples/cloud/azure/` | All three provider examples are in place. |
| `examples/cloud/vendor/pytest_pqtls-0.8.0-py3-none-any.whl` | The existing cloud demo can reproduce its recorded baseline. Test any future upgrade separately. |
| `local-example/report/report.pdf` | The featured example report is present alongside its HTML and JSON evidence. |

**Portable bootstrap.** Use the Python 3.10+ program in the appendix. Save it temporarily outside the target checkout. It checks both exact ZIP digests and their internal manifests, preserves executable permissions on Unix, and assembles into a new directory. Pass absolute paths appropriate to this machine. On Windows, `py -3` can replace `python`.

```text
python assemble_pqtls.py "<directory containing both ZIPs>" "<new project or staging directory>"
```

For an existing checkout, assemble into a fresh sibling directory, then compare it with the checkout before copying files. Bring in missing files and merge intentional differences. If a cloud directory is already present, compare its contents before integrating it. On a rerun, reuse the existing integration. Keep the original ZIPs as import evidence outside the working tree.

The imported checksum files describe historical release snapshots. Verify them before editing navigation or policy files. Document their provenance and generate the next distribution manifest when packaging a new release. Once the source tree has intentional edits, verification of the **original ZIPs** remains the reproducible baseline.

## 3. Adopt the documentation and PDF policy

**Decision:** Markdown is the maintained project documentation. Keep every existing PDF. Feature **one example deployment report** in the project overview. Routine feature work, documentation edits, translations and pull requests should create **zero new or modified tracked PDFs**.

| Material | How to handle it |
|---|---|
| Current guidance | Maintain `README.md`, `docs/`, `CONTRIBUTING.md`, `LIMITATIONS.md`, `ACCESSIBILITY.md`, `ROADMAP.md` and component guides as Markdown. Link related guides instead of duplicating them. |
| Featured PDF | Link the existing `local-example/report/report.pdf` once from the README with the label **Example deployment report (PDF, local loopback)**. Keep the adjacent JSON link for the underlying evidence. This PDF shows one captured run. It is not a complete project manual or a current production result. |
| Archived PDFs | Preserve the 156 PDFs under `editions/`, the featured PDF, and the four cloud sample PDFs in their existing locations. That is **161 existing PDFs** after integration. Their timestamps, file contents, evidence labels and sibling sources belong to their original snapshots. |
| Future reports | The current reporter writes HTML and JSON to a new output directory. PDF rendering is not supported by the current core. Keep normal CI output as logs, JSON and test artifacts. |
| Tests and CI | Test the current HTML/JSON reporter with ReportLab unavailable. The bundled GitLab job makes deployment reporting opt-in with `PQTLS_REPORTS=1`. Leave ordinary docs jobs independent of report generation. |

During setup, add a short version of this policy to the docs index and contribution guide. Link the cloud examples from the root README, the docs index and repository map. Update the sentence in `LIMITATIONS.md` that calls the examples a separate companion so it points to their integrated location and still states the offline-only cloud validation status. Preserve the historical reports and review records. Keep this handoff at `docs/agent-handoff.md` and link to it from the documentation index, leaving the project’s existing `AGENTS.md` as the agent entry point.

## 4. Establish the local baseline

Read `AGENTS.md`, `docs/first-run.md`, `LIMITATIONS.md`, `verification/0.9.1.md` and `examples/cloud/VERIFICATION.md` first. Use `pytest-pqtls/TESTING.md` for component-specific commands. Put virtual environments, caches and generated outputs outside tracked files.

**Choose the runtime.** Python 3.10+ supports offline inventory. The release’s full group-aware TLS run used Linux x86-64, Python 3.15.2 and OpenSSL 3.5.9. On Windows, native Python can run the inventory. An available WSL2 Linux environment is a practical choice for the Linux collector and full TLS baseline. Do not equate missing runtime support with a classical handshake. Record what you found on this machine.

```sh
python -c "import sys, ssl; print(sys.version); print(ssl.OPENSSL_VERSION); print('set_groups:', hasattr(ssl.SSLContext, 'set_groups'), 'group:', hasattr(ssl.SSLSocket, 'group'))"
```

Use a fresh virtual environment. For example, run `python -m venv .venv` from the root, activate it with `. .venv/bin/activate` on a POSIX shell, or use `.\.venv\Scripts\Activate.ps1` in PowerShell. If script activation is restricted, invoke the environment’s executables directly. Make sure a root-local virtual environment is ignored by Git.

**Smoke-test the delivered wheel first.** Run the following from the repository root. The install may need network access to obtain dependencies. This checks the archived wheel's offline inventory without installing its historical `reports` extra.

```sh
python -m pip install "./pytest-pqtls/dist/pytest_pqtls-0.9.1-py3-none-any.whl[test]"
python -c "from importlib.metadata import version; import pytest_pqtls; print(version('pytest-pqtls'), pytest_pqtls.__file__)"
pqtls-scan --no-progress ./pytest-pqtls/examples/orders
python examples/cloud/validate_examples.py
```

The version should be 0.9.1, and the wheel smoke test should import from the virtual environment. The inventory should contain one Python file, two FastAPI routes (`/health`, `/orders`), one HTTPX call referencing `ORDER_SERVICE_URL`, and zero diagnostics. The cloud validator should report four passing groups: AWS, GCP, Azure, and samples/links. The three provider samples were measured on loopback. A passing validator establishes offline consistency.

**Run the current source suites in the editable workspace.** Use the `test` extra only. ReportLab-absent verification needs a clean environment: installing `.[test]` does not remove an already installed ReportLab.

```sh
cd pytest-pqtls
python -m pip install -e ".[test]"
python -c "import pytest_pqtls; print(pytest_pqtls.__file__)"
python -m pytest -q -rs tests examples
python -m pytest -q tests/test_discovery.py tests/test_terminal.py
cd ..
```

Confirm the editable import resolves inside this checkout’s `pytest-pqtls/src/`. Record local failures and skips by reason. On a machine without group inspection, finish the source scan, structural validation and applicable tests, and label the TLS part pending. On a Linux host with Rust available, also run `cargo test --manifest-path pytest-pqtls/collector/Cargo.toml --locked`.

**Historical PDF reproduction (separate owner approval required).** Use the archived wheel and its original tests in a separate historical environment, never the environment used for current core verification. The historical wheel install was:

```sh
python -m pip install "./pytest-pqtls/dist/pytest_pqtls-0.9.1-py3-none-any.whl[test,reports]"
```

Historical comparison: Python 3.15.2 had **121 passed, one optional PDF skip**. A Python 3.12.16 subset had **34 passed, three group-inspection skips**. With the reports extra and a capable interpreter, an additional passing PDF test is expected for the archived wheel and its original tests, not for current source. See the [recorded baseline commands and results](local-setup.md). This baseline is evidence of historical behavior, not an approved dependency list for the next release.

## 5. Give the development team a prioritized queue

| Priority | Task | Acceptance evidence |
|---|---|---|
| First | Resolve the interrupted-probe verdict and lost parallel pytest worker findings. | Automated regressions show an interrupted or incomplete observation cannot produce a successful enforced gate or a fresh all-hybrid snapshot. |
| First | Resolve the other three inherited findings: fixture timing during handshake failures, metrics output path handling, and helper-process cleanup after deadlines. | A focused test and recorded disposition for each finding. Read the original H1–H5 review in `editions/en/review/technical-review.md`. |
| Next | Verify dashboard rendering, keyboard and screen-reader behavior, then plan one provider staging run. | Separate local, browser, assistive-technology and live provider observations. Cloud testing gets an owner, authorized account, budget and cleanup plan before provisioning. |
| Later | Evaluate upgrading the cloud demo’s pinned 0.8.0 wheel and expanding discovery based on real repositories. | Side-by-side local results and explicit coverage limits before changing the embedded baseline. |

## 6. Document the capability requirements for the development team

**Onboarding deliverable:** Create or update `docs/capability-requirements.md` in the assembled repository. Link it from the documentation index and the roadmap. Carry every requirement below into that document and refer to its stable ID from the development queue. The setup agent owns writing and verifying the requirements against the installed 0.9.1 baseline. Feature implementation belongs to subsequent development work. Leave the feature status as **Proposed** unless the agent can point to working implementation and test evidence.

The priorities below are suggested implementation order. First address the five existing reliability findings in section 5. P1 focuses on a small team adopting PQ-TLS in CI, P2 expands inventory and protocol coverage, and P3 covers specialist workflows. Document all three priorities during onboarding. Record dependencies where work can proceed incrementally.

**License policy for implementation and distribution.** Keep original PQ-TLS code under MIT. Use only third-party software available under MIT or Apache-2.0 for the nine additions, including optional adapters and their required tools. Record the selected license for any dual-licensed dependency. For each candidate, review the exact files and versions to be used, their transitive dependencies, and what the wheel or image will actually distribute. Record copyright, license and applicable notice files, and mark modifications where required. Keep a candidate with unknown terms pending. Use an eligible alternative or implement the capability in PQ-TLS when a candidate falls outside the policy.

PostQuant's code is MIT. QuantaKrypto's code is generally Apache-2.0, with file-specific terms for some artifacts. Evaluate the selected files for each integration. CipherIQ's GPL-3.0-or-later analyzer is a comparison reference only. For the existing baseline, record that the visibility Compose example references Grafana OSS (AGPLv3) and the optional PDF generator uses ReportLab (BSD). See the [current reporting and showcase boundary](capability-requirements.md#implementation-and-distribution-licenses). Retain the historical PDFs. Inventory the remaining release dependencies before describing a complete distribution as MIT/Apache-2.0 only.

License sources: [PostQuant](https://github.com/postquantdev/postquant/blob/main/LICENSE), [QuantaKrypto file declarations](https://github.com/quantakrypto/pqc-tools/blob/main/REUSE.toml), [CipherIQ](https://github.com/CipherIQ/pqc-flow/blob/main/LICENSE), [Grafana](https://grafana.com/licensing/), [ReportLab 4.x](https://pypi.org/project/reportlab/4.4.10/).

| ID and priority | Required capability | Acceptance test the team should write | Build or integrate direction to evaluate |
|---|---|---|---|
| REQ-01 · P1 | **SARIF export.** Publish actionable source findings with a stable rule ID, relative file path, line, severity and message. Preserve whether each item is a static finding, observed negotiation or unresolved mapping. | Export a fixture with a known source location. Validate the SARIF against the selected consumer’s supported schema, resolve the location to the correct line, and confirm stable IDs on a repeated run. An unresolved origin must never be reported as a successful handshake. | Reuse an existing SARIF writer or map the toolkit’s finding records to SARIF. Document which findings can carry a source location. |
| REQ-02 · P1 | **GitHub pull-request integration.** Provide a reusable GitHub Action or workflow that runs the toolkit, publishes SARIF to code scanning where available, and supports gating newly introduced findings against a baseline. | In a test repository, introduce one known finding alongside one pre-existing finding. Verify the new finding appears at the correct line and the new-findings policy gates only the new item. An interrupted or inconclusive run must retain its own verdict. Document upload permissions and the fallback artifact when upload is unavailable. | Package the existing CLI with a thin GitHub integration. REQ-01 supplies the export; the existing GitLab template remains a separate supported path. |
| REQ-03 · P1 | **CycloneDX cryptographic bill of materials (CBOM).** Export cryptographic assets and their available evidence in a documented CycloneDX version. Start with verified, representable observations and expand coverage with REQ-04 and REQ-05. | Validate a sample BOM against its declared schema. Check that the observed group is traceable to an endpoint observation, a source-only asset is labeled as such, and unresolved evidence never invents an algorithm. Two runs against the same fixture should retain stable asset references. | Evaluate an existing CycloneDX library or an adapter to a third-party inventory engine. Document fields that cannot be populated from PQ-TLS evidence. |
| REQ-04 · P2 | **Algorithm inventory and contextual risk grading.** Identify cryptographic uses in Python, JS/TS, Go, Java, C/C++ and Rust. Record algorithm, location, use and confidence. Include explainable severity, a documented readiness-grading policy, and a migration recommendation when justified. Preserve existing Kotlin/Spring route discovery. | For each claimed language, specify a positive fixture, an unrelated look-alike and a known blind spot. Distinguish a legacy hash used as a non-security checksum from its use for authentication. A fixture with uncertain context should explain the uncertainty and how it affects grading. | Compare PostQuant and QuantaKrypto adapters on shared fixtures before proposing additional parsers. Keep tool-specific scores and provenance visible when importing results. |
| REQ-05 · P2 | **Infrastructure cryptography inventory.** Cover configuration surfaces such as Terraform/OpenTofu, cloud KMS references, Kubernetes, cert-manager, Istio and artifact-signing configuration. Define coverage separately for each surface. | Use offline configuration fixtures to locate a known resource and property, distinguish a literal policy from an unresolved variable, and preserve its file location. A declaration in a template must be identifiable as configuration evidence even if it has never been deployed. | Evaluate QuantaKrypto’s configuration detectors. Treat the shipped cloud templates as fixtures where applicable, and retain the independent NGINX drift measurement. |
| REQ-06 · P2 | **Additional protocol checks.** Extend the current HTTPS scope to explicitly configured service endpoints for SSH, mail TLS negotiation (SMTP, IMAP and POP3), and PostgreSQL TLS negotiation. Specify what can be learned for each protocol. | Use an owned loopback service or recorded protocol fixture per adapter. Distinguish offered algorithms, selected algorithms, completed negotiation, and insufficient evidence. Unsupported services or failed trust checks must produce an explicit reason. | Evaluate qProbe as a protocol adapter. Compare its reported evidence with the existing verified HTTPS probe before normalizing results. |
| REQ-07 · P3 | **Offline packet-capture analysis.** Accept a supplied PCAP as a source of flow-level evidence where NGINX logs are unavailable. Document protocol and capture limitations. | A known TLS or SSH capture identifies the expected flow and distinguishes offered from selected algorithms where observable. A partial capture remains unknown. Preserve the difference between flow counts and the existing NGINX request counts. If QUIC is proposed, specify and test it separately. | Evaluate an MIT- or Apache-2.0-licensed reader, or implement a focused reader under MIT. Verify the supported workflow on a machine without CipherIQ installed. |
| REQ-08 · P3 | **MCP integration for coding agents.** Expose documented, machine-readable project tools for local source inventory, reading evidence, and explicitly configured endpoint checks. | A compatible MCP client discovers the tools, runs the bundled orders inventory and gets the same findings as the CLI. Invalid parameters, unmapped destinations and unavailable runtime capabilities yield structured errors or inconclusive results. | Wrap the existing library or CLI contracts and compare with QuantaKrypto’s MCP design. Preserve the existing repository agent skills. |
| REQ-09 · P3 | **Cryptographic implementation conformance testing.** Support a workflow for testing ML-KEM, ML-DSA and SLH-DSA implementations against identified reference vectors. Record algorithm, implementation, vector-set provenance and test result. | A referenced known-answer vector passes for a reference implementation and a deliberately mismatched expected output fails. Report missing vector coverage explicitly. Describe the scope as vector-based tests and keep formal certification claims separate. | Evaluate QuantaKrypto Sieve or another maintained harness as an optional integration. Keep these results distinct from application-client and endpoint TLS tests. |

For every ID, document the user scenario, the nearest existing PQ-TLS feature, the gap, dependencies, proposed owner or role, acceptance evidence and a build-versus-integrate recommendation. Where a third-party tool is a candidate, record its upstream URL, version or commit reviewed, license, runtime and maintenance implications, and any local evaluation actually run. Mark upstream README claims as documented until tested. No PDF rebuild is part of this deliverable.

**Comparator references:** [QuantaKrypto pqc-tools](https://github.com/quantakrypto/pqc-tools), [qProbe protocol coverage](https://github.com/quantakrypto/pqc-tools/blob/main/packages/qprobe/README.md), [PostQuant](https://github.com/postquantdev/postquant), and [CipherIQ pqc-flow](https://github.com/CipherIQ/pqc-flow).

## 7. Handoff checklist

Leave a short local setup record for the team with the repository path, branch or local baseline, Python/OpenSSL versions, installed-wheel and editable-import paths, and commands actually run. Include pass/fail/skip counts, links to relevant evidence, and a reason and owner or next action for anything still open.

Before handing over, open `docs/capability-requirements.md` from the docs index. Confirm REQ-01 through REQ-09 each have a status, proposed priority, acceptance case, dependencies and build-versus-integrate recommendation. Carry over the MIT/Apache-2.0 policy, identify candidate licenses and unresolved dependency checks, and record the existing release findings. Verify the roadmap links to this document.

Check that both release manifests verified at import, the cloud validator runs from `examples/cloud/`, current navigation links resolve, and all 161 imported PDF byte digests still match their original archives. Treat integration edits and the initial import separately when reviewing the Git diff. A new teammate should be able to open the README, find the cloud templates, locate the featured report, and follow the separate first run without contacting the first agent.

## Appendix. Portable verified archive assembly

Run this one-time helper from a temporary location. It only assembles local files. It does not initialize Git, install dependencies, contact a provider or modify an existing repository.

```python
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import os
import sys

PACKAGES = (
    ("pqtls-0.9.1-complete-accessibility.zip", "pqtls-0.9.1/", ".",
     "eff73f1aad31f3e94203b2e1f77800de1a372145e7dcb9a8dee14cfd043f6e49"),
    ("pqtls-cloud-examples.zip", "pqtls-cloud-examples/", "examples/cloud",
     "b269202b7d5aa9a2dd5fd863f6510f1c6c9d8c97caafffe5cd86167000a796dd"),
)

def unpack(source, prefix, target, expected):
    data = source.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{source.name}: unexpected archive SHA-256")
    with ZipFile(BytesIO(data)) as archive:
        manifest = archive.read(prefix + "SHA256SUMS")
        hashes = {}
        for line in manifest.decode().splitlines():
            digest, name = line.split("  ", 1)
            hashes[name] = digest
        names = {p.filename for p in archive.infolist() if not p.is_dir()}
        if names != {prefix + p for p in (*hashes, "SHA256SUMS")}:
            raise ValueError(f"{source.name}: manifest does not cover the archive")
        for member in sorted(names):
            name = member.removeprefix(prefix)
            rel = PurePosixPath(name)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"Unexpected member {name}")
            content = archive.read(member)
            if name in hashes and sha256(content).hexdigest() != hashes[name]:
                raise ValueError(f"Checksum mismatch: {name}")
            dest = target.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(content)
            mode = archive.getinfo(member).external_attr >> 16
            if os.name == "posix" and mode & 0o111:
                dest.chmod(dest.stat().st_mode | (mode & 0o111))

if len(sys.argv) != 3:
    raise SystemExit("Usage: python assemble_pqtls.py DOWNLOAD_DIR NEW_REPO_DIR")
downloads, destination = (Path(arg).expanduser().resolve() for arg in sys.argv[1:])
if destination.exists():
    raise SystemExit("Destination already exists. Use a fresh staging directory.")
destination.parent.mkdir(parents=True, exist_ok=True)
with TemporaryDirectory(dir=destination.parent) as temp:
    tree = Path(temp) / "assembled"
    for filename, prefix, folder, digest in PACKAGES:
        unpack(downloads / filename, prefix, tree / folder, digest)
    tree.rename(destination)
print(f"Verified both archives and assembled {destination}")
```
