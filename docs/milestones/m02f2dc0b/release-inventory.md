# PQ-TLS 0.10.0 release inventory

> **About this public repository.** The public history starts from a snapshot taken on 2026-12-07. The commits, branches, pull requests and `.temp/` receipts named in these records belong to the earlier private development history and are not published here.

The local delivery uses the exact P2-T09 replacement candidate. The [delivery evidence](test-evidence.md) records Phase 2 results, the Phase 3 local scope and recovery instructions. Publication requires a separate owner decision. (Version 0.10.0 was published on 7 December 2026.)

## Phase 2 verified replacement candidate

The candidate is `pytest_pqtls-0.10.0-py3-none-any.whl`, 115,162 bytes, built from `72f0cba7af9836c2a6915a091659b256a3b1c22547ed6eb84529ec7184266b36`. Its SHA-256 is `16921ee6d9cbcf149b23bdf485a1f939068e3c5e2342f4165c9c5a3361f6d472`.

The detached set's checkout-local location is `.temp/retained-releases/pqtls-0.10.0/` under the original project checkout. Git ignores the retained files. Obtain them from the local operator when reviewing from another checkout. Preserve the directory tree, including `.github/actions/` and `pytest-pqtls/`, and check the files from the retained directory root with `sha256sum --strict -c SHA256SUMS`.

| Detached evidence | SHA-256 |
|---|---|
| `SHA256SUMS`, 15 entries verified in P2-T09 | `686e887cefe0b5a95051ef48cd915893157c1400e55fca701cc5a1123d4bc219` |
| `release-manifest.json` | `da9e6cf280e1a01fe6cb5bfdb902e4aaeb81212e79b966162b4102371bf8ab24` |
| `THIRD_PARTY_NOTICES.md` | `c57ca0febe8d759bb08d40968f50148ce28944875b19ac12cc0d810baa0823e2` |

The manifest and notices cover the approved files and the documented external dependency closures. The retained manifest preserves its audited Phase 2 bytes and records `publish_ready: false`. Its builder entry identifies CPython 3.15.0rc2, pip 26.2.1, setuptools 84.2.1 and source epoch `1796446667`. A fresh offline build of the exact snapshot matched the retained wheel byte for byte. See the [reproduction receipt summary](test-evidence.md#exact-wheel-reproduction) and [package and profile results](test-evidence.md#phase-2-source-and-installed-gates).

The two CI definitions expect operator-provided host tooling. The ten opt-in showcase files are configuration and reference material and require the matching checkout, including the [collector rules](../../../pytest-pqtls/collector/examples/pqtls-live.rules.yml) and [monitoring rules](../../../pytest-pqtls/monitoring/pqtls.rules.yml). The manifest records the three upstream image digests observed in Phase 2. The checked-in Compose file uses tags. The separately licensed images and audited dependency wheels stay outside the detached set, as do the runtimes, tools, archived assets, vectors and full-tree archives.

### Install with the reviewed wheel

The local handoff stores seven verified requirements files in `.temp/retained-releases/pqtls-0.10.0-handoff/offline-pins/` in the original checkout. Their hashes match the manifest profiles. Use the file that matches the platform and interpreter, for example `wsl-stable-core.pins.txt` or `windows-310-core.pins.txt`. The local handoff supplies the matching dependency archives in `.temp/retained-releases/pqtls-0.10.0-handoff/offline-wheelhouse/` under the original checkout. Run `sha256sum --strict -c SHA256SUMS` from that directory before using it as `WHEELHOUSE`. The project wheel remains in `RELEASE_DIR`. Keep these local installation inputs outside the detached release set.

Use a fresh environment and a reviewed local wheelhouse. Set `RELEASE_DIR` to the verified detached directory and `WHEELHOUSE` and `AUDITED_REQUIREMENTS` to the dependency archives and matching hash-pinned requirements for the intended profile. The profile includes the candidate wheel and every required dependency. The installed offline commands work without the toolkit checkout.

```sh
python -m pip install --no-index --only-binary=:all: --require-hashes \
  --find-links "$RELEASE_DIR" --find-links "$WHEELHOUSE" -r "$AUDITED_REQUIREMENTS"
pqtls-scan --help
pqtls-scan --no-progress /path/to/your/source
```

For an expected result and recovery steps, see the [first-run guide](../../first-run.md) and [local recovery](test-evidence.md#local-install-and-recovery).

## Approved local inventory

| Surface | Scope and evidence |
|---|---|
| Core Python package | One `pytest-pqtls` wheel from the approved snapshot. The wheel remains MIT and declares only the `[test]` extra. Verify its actual `METADATA`, entry points, `RECORD`, project license bytes and file inventory. Core reporting is HTML and JSON. |
| Detached evidence | `SHA256SUMS`, `release-manifest.json` and `THIRD_PARTY_NOTICES.md` accompany the reviewed outputs as separate files. Generate them from the actual files and verified notices. |
| Owned GitHub CI | [`.github/actions/pqtls-pr-check/action.yml`](../../../.github/actions/pqtls-pr-check/action.yml) is a separate reviewed path. Record its exact bytes and referenced dependencies. |
| Owned GitLab CI | [`pytest-pqtls/ci/gitlab-pqtls.yml`](../../../pytest-pqtls/ci/gitlab-pqtls.yml) is a separate reviewed path. The local loopback gate checks the literal Bash block with installed commands. This is not a hosted CI result. |
| Separate opt-in showcase | Refer to the [showcase setup](../../../pytest-pqtls/visibility/README.md) and its upstream Grafana, Prometheus and node-exporter images and licenses. Its Compose file also mounts repository-relative rules from `collector/examples/` and `monitoring/`. The wheel contains the core Python package. Verify any showcase image digest, layers and notices separately. |

No source archive, container, bundled Python runtime, provisioner or historical artifact is proposed as part of the core wheel. Preserve the existing archived wheels, reports, PDFs and checksum manifests in place. In particular, the archived `pytest_pqtls-0.9.1-py3-none-any.whl` has SHA-256 `711e799d4428223ffd260b890929f9c2bacc8ddc4ded773aed9c51c6500dc9f4` and contains the historical `[reports]` extra. The T24 scratch wheel has the same basename but SHA-256 `70ffedae192e39f4670a2ac7de366a8da7ed534a14ad5c94859ed94b0c031755` and declares only `[test]`. Identify every artifact by its full digest.

## Coordinator-only scratch build commands

Use the [milestone's prepared environment and package gates](todo.md#6-test-policy-and-command-catalog). Run offline in the designated checkout with the existing tools, an empty scratch output and a review of the snapshot and build inputs. Leave `dist/` and the prepared `.venv` untouched. The version in the approved snapshot must already match the owner decision.

- Set `PY` to the prepared interpreter and `PQTLS_SOURCE_REVISION` to the recorded full approved commit. Set `PQTLS_APPROVED_VERSION` and `PQTLS_APPROVED_SCOPE` from the exact owner decision. Record those inputs, the toolkit tree, the source epoch, and the interpreter and build backend identities in the run evidence.
- Use a verified eligible backend already present in the approved environment. If separately authorized, `PQTLS_SCRATCH_BACKEND_SITE` may point to a verified scratch backend and its audited closure. Before building, check the exact backend version, import origin, archive hashes, vendored components and notices against the approval. Stop if anything differs or an input is missing. If the release uses a scratch backend, verify its import origin before building. The T26 approval covers scratch use of `setuptools==84.2.1`, wheel SHA-256 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`, with all 17 notices retained.

```bash
set -euo pipefail
: "${PY:?Set the prepared interpreter}"
: "${PQTLS_SOURCE_REVISION:?Set the recorded full source revision}"
: "${PQTLS_APPROVED_VERSION:?Set the owner-approved version}"
: "${PQTLS_APPROVED_SCOPE:?Set the exact owner-approved output scope}"
ROOT=$(git rev-parse --show-toplevel)
OUT=$(mktemp -d "$ROOT/.temp/m02f2dc0b/artifacts/t26.XXXXXX")
mkdir -p "$OUT/source" "$OUT/wheels" "$OUT/installed" "$OUT/run" "$OUT/tmp"
export TMPDIR="$OUT/tmp"
export SOURCE_DATE_EPOCH
SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$PQTLS_SOURCE_REVISION")
git archive "$PQTLS_SOURCE_REVISION" | tar -xf - -C "$OUT/source"
(
  unset PYTHONPATH
  if [ -n "${PQTLS_SCRATCH_BACKEND_SITE:-}" ]; then
    test -d "$PQTLS_SCRATCH_BACKEND_SITE"
    export PYTHONPATH="$PQTLS_SCRATCH_BACKEND_SITE"
    "$PY" -c 'import pathlib, sys, setuptools; assert pathlib.Path(setuptools.__file__).resolve().is_relative_to(pathlib.Path(sys.argv[1]).resolve())' "$PYTHONPATH"
  fi
  cd "$OUT/run"
  "$PY" -m pip --isolated --disable-pip-version-check wheel \
    --no-index --no-deps --no-build-isolation --no-cache-dir \
    --wheel-dir "$OUT/wheels" "$OUT/source/pytest-pqtls"
)
set -- "$OUT"/wheels/*.whl
test "$#" -eq 1
WHEEL=$1
test -f "$WHEEL"
case "$(basename "$WHEEL")" in
  "pytest_pqtls-${PQTLS_APPROVED_VERSION}-"*.whl) ;;
  *) printf '%s\n' "Built wheel does not match the approved version" >&2
     exit 1 ;;
esac
sha256sum "$WHEEL"
```

Retain the build log and digest. Use the same digest for offline package validation. A reproducibility check compares exact bytes from a second fresh scratch build with the same reviewed inputs and `SOURCE_DATE_EPOCH`. Record the comparison result.

Prepare a reviewed per-profile `PQTLS_HASHED_REQUIREMENTS` manifest and local `PQTLS_WHEELHOUSE`. Include the exact wheel just built and every dependency required in the profile. Use hash-pinned local artifacts only, with no network URLs in the requirements. Derive the lock from the reviewed wheelhouse. Run from outside the source snapshot and compare the install report and resolved dependencies with the approved profile. Keep the build backend isolated from the installed test path.

```bash
: "${PQTLS_HASHED_REQUIREMENTS:?Set the reviewed hashed profile requirements}"
: "${PQTLS_WHEELHOUSE:?Set the reviewed local wheelhouse}"
(
  unset PYTHONPATH
  cd "$OUT/run"
  "$PY" -m pip --isolated --disable-pip-version-check install \
    --ignore-installed --only-binary=:all: --no-index --require-hashes --no-cache-dir \
    --find-links "$OUT/wheels" --find-links "$PQTLS_WHEELHOUSE" \
    --target "$OUT/installed" --report "$OUT/install-report.json" \
    -r "$PQTLS_HASHED_REQUIREMENTS"
  PYTHONPATH="$OUT/installed" PQTLS_WHEEL_SITE="$OUT/installed" PQTLS_CANDIDATE_WHEEL="$WHEEL" \
    "$PY" -S -m pytest -q -rs -p no:cacheprovider --basetemp "$OUT/pytest" \
    "$OUT/source/pytest-pqtls/tests/test_release.py" "$OUT/source/pytest-pqtls/tests/test_reporting.py"
)
```

The wheel test reads the explicit archive without installing it. The installed reporter test uses the selected overlay with ReportLab blocked before import. The GitLab test exercises the generated scripts and verified loopback on group-aware Linux/WSL2 when the installed target is set. Without `PQTLS_WHEEL_SITE`, the same test runs a source-suite control, which is not installed evidence. The Windows lane covers offline checks. Run closure checks for each profile in a separate scratch target.

## Assemble the detached evidence from actual files

Confirm the owner-approved scope against the exact output tree before producing any detached files. For every actual artifact in `release-manifest.json`, record the relative path, byte count, SHA-256, role, source revision or upstream origin, applicable terms and notice reference. Include separate entries for reviewed CI paths if included in the approved output scope. Mark upstream-only references separately from redistributed bytes. Reject missing, empty, ambiguous or unaudited entries. Record the manifest schema version, package version, tool and runtime provenance, profile evidence and outstanding dispositions. Inventory the files actually present.

Build `THIRD_PARTY_NOTICES.md` from the actual redistribution scope. Identify the exact artifact and selected terms for each dependency, any exact owner exception, and each required notice and embedded component. Retain all applicable license and notice text, including full conjunctive notices. Then write detached `SHA256SUMS` for the reviewed files, including the final manifest and notices. Only the detached checksum file lists the manifest digest. Verify the detached digests and compare against the approved paths before any handoff. Keep historical manifests and `dist/` intact.

The [T24 runtime audit](runtime-license-audit.json) records exact dependency archives, the validation-host limits and the Windows 3.10 diagnostic install. The [T25 tool audit](tool-license-audit.md) records separate test/build, native-tool, CI and showcase evidence and unresolved terms. The approvals apply to the exact artifacts recorded in those audits. [P2-T09](test-evidence.md#phase-2-source-and-installed-gates) verified the replacement bytes, seven isolated profiles, applicable notices and embedded library provenance. A new release interpreter requires its own review.

## Verified local candidate

The T26 candidate is historical. Two approved offline builds from `c686878dfdf24f173560e9fddb39dfcfbe5ebeaf6008af0feb253373acc38e9e` produced byte-identical wheels of 114,825 bytes with SHA-256 `e7a085e08b726c09cf7f56efef38ffe1de6fa9c5914455df30e7e390935f9792`. The independent review verified both builds and all 15 detached entries. The exact T26 wheel and ten hash-pinned dependencies passed 34 installed Linux/WSL2 cases. The original source, detached evidence and build log were recorded in milestone scratch under `artifacts/t26-codex.k4hOcr/`. [T26 checkpoint](todo.md#t26-completion-and-phase-2-preflight)

## Phase 2 qualified candidate

The first Phase 2 build came from `0841a05d8900acfb97ec85c150833cbad01c7f80f5f78b557033fe20188c3d8d`. The 114,825-byte wheel has SHA-256 `bfea696d2fe3628f6740952cf145080746fb4500cbe19064293c320437535160`. The replacement supersedes it for distribution after the independent review and accepted fixes. All 15 historical detached entries verified. The original detached manifest, notices and checksum list were recorded in milestone scratch under `test-evidence/p2-t06-codex.oWBUZm/review-output-qualified/`. [P2-T06 audit](todo.md#p2-t06-exact-artifact-and-license-audit) · [Independent review](review-ledger-m02f2dc0b-P2-20261205-0458.md)
