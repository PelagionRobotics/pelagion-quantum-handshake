# Local ACVP known-answer controls

These opt-in checks compare selected NIST ACVP cases with a local OpenSSL 3.5.9 reference build, whose SHA-256 you record yourself, on Linux/WSL. The default profile and flags still check only two ML-KEM-768 decapsulation cases. The separate signature profiles below are selected explicitly. These results are not ACVP certification, general FIPS conformance, TLS observations, or validation of production keys or deployments. No vector or executable is shipped, downloaded, or installed by the runner.

## ML-KEM inputs

- **Vectors:** NIST [ACVP-Server `c719d09ba78c58c8a2083f0967c23fafb2e088bc`](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/ML-KEM-encapDecap-FIPS203), `gen-val/json-files/ML-KEM-encapDecap-FIPS203`. Use a local directory containing `prompt.json`, `expectedResults.json`, `internalProjection.json`, and the corresponding upstream README saved as `NIST-ACVP-README.md`. The runner checks all four files against the exact sizes and SHA-256 pins in `conformance.py`. Keep NIST attribution and notices with these local inputs; this workflow does not authorize redistribution.
- **Cases:** `vsId` 42, `tgId` 5, decapsulation VAL positive cases `tcId` 86 and 88. For each case the expanded decapsulation key and ciphertext come from `prompt.json`; the independent shared-secret expectation comes only from `expectedResults.json`. `internalProjection.json` must corroborate all three.
- **Reference:** Pass the standalone OpenSSL binary by absolute path, with the SHA-256 of that exact build that you recorded when you built it (see below). The runner compares the digest and checks the `OpenSSL 3.5.9` version line, including its library version. Do not compute the digest from the binary at the time of the check, and do not use the system `openssl` from `PATH`.
- **Workspace:** Supply an existing absolute local directory set aside for this check. It is used only as the child working directory and `TMPDIR`; the runner does not stage the executable, vectors, or output there. Supply real paths without symlink components for the input directories, executable, and workspace.
- **Runtime:** Linux/WSL with Python `os.memfd_create`, the `fcntl` module, and accessible `/proc/self/fd`. The runner uses Linux UAPI seal numbers directly, so Python need not export `F_ADD_SEALS` or `F_GET_SEALS`. Missing anonymous staging support produces `unavailable`, with no disk fallback or permission changes to the workspace.

## Reproduce the reference build

Use the [official OpenSSL 3.5.9 release archive](https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz) and [official SHA-256](https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz.sha256). The verified archive hashes to `603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a`; its [license](https://github.com/openssl/openssl/blob/openssl-3.5.9/LICENSE.txt) is Apache-2.0. Check the archive against the official SHA-256 and unpack it in a scratch directory. With `OPENSSL_SOURCE` pointing to the unpacked source, run from a separate empty build directory on x86-64 Linux or WSL:

```sh
"$OPENSSL_SOURCE/Configure" linux-x86_64 no-shared no-module no-tests
make build_sw
./apps/openssl version
sha256sum apps/openssl
```

Record the printed digest and use it as `PQTLS_T20_REFERENCE_SHA256`; do not assume every build produces identical bytes. The maintainer's build had SHA-256 `59ce9f4f7d394b1c7104800dea1c1fceb2ee599029ab7ef59daf6ff54c90d5ee` and reported `OpenSSL 3.5.9 29 Sep 2026 (Library: OpenSSL 3.5.9 29 Sep 2026)`. The build completed despite a DrvFS clock-skew warning. A separate WSL precheck with sealed anonymous files matched both known answers and rejected both changed expectations using that same build. Windows-backed scratch did not enforce private file modes, so the runner does not use it to store case material.

## Run the ML-KEM controls

Set the following environment variables, then run the focused pytest gate from the toolkit directory (`pytest-pqtls/`) with the test dependencies installed. Each path is absolute and points to the local inputs above or to the workspace directory. `T20` and `T21` in the variable names are the internal task numbers under which the ML-KEM and signature controls were added.

| Variable | Value |
|---|---|
| `PQTLS_T20_VECTORS` | Directory containing the four pinned input files |
| `PQTLS_T20_REFERENCE` | Your reference build's `apps/openssl` executable |
| `PQTLS_T20_REFERENCE_SHA256` | The SHA-256 you recorded for that executable |
| `PQTLS_T20_WORKSPACE` | Existing directory for the child `cwd` and `TMPDIR` only |

```sh
export PQTLS_T20_VECTORS PQTLS_T20_REFERENCE PQTLS_T20_REFERENCE_SHA256 PQTLS_T20_WORKSPACE
export PQTLS_T20_REQUIRE_LOCAL=1
python -m pytest -q -rs -p no:cacheprovider tests/test_conformance.py -k 'ml_kem or missing_coverage'
```

The required-local setting prevents missing inputs from silently skipping the real controls. Without any local configuration, pytest reports those controls as skipped with **no evidence**. The missing-coverage tests always run. A partial input configuration fails the real-control tests rather than counting as a pass.

For the standalone JSON report:

```sh
python -m pytest_pqtls.conformance \
  --vectors "$PQTLS_T20_VECTORS" \
  --reference "$PQTLS_T20_REFERENCE" \
  --reference-sha256 "$PQTLS_T20_REFERENCE_SHA256" \
  --workspace "$PQTLS_T20_WORKSPACE"
```

Run again with `--flip-expectation` to flip one bit of each independently loaded expected result in memory. Do not change the pinned input files. The expected positive result is `pass`, exit **0**, and both cases `pass`. The flipped control must produce `mismatch`, exit **1**, and both cases `mismatch`. Missing inputs, unsupported platforms, invalid pins, failed reference calls, and incomplete coverage produce `unavailable`, exit **2**, with a fixed reason code. An unavailable run is not evidence of a match or a mismatch.

### JSON report fields

- Top level: `schema_version`, `algorithm`, `parameter_set`, `operation`, `control`, `status`.
- `vectors`: `set`, `commit`, `vsId`, `tgId`, `pin_sha256`, `verified`.
- `reference`: `implementation`, `required_version`, `verified`; `pin_sha256` once the supplied pin is accepted, and `version` only after version verification.
- Each `cases` entry: `tcId`, `status`. A top-level or case `reason` appears for its corresponding unavailable result. Top-level `missing_inputs` appears when required flags are absent.

The report contains no key, ciphertext, shared secret, subprocess output, or local path. File reads and binary staging are bounded. The executable (`0500`), [RFC 9935 expanded PrivateKeyInfo](https://www.rfc-editor.org/rfc/rfc9935.html), and ciphertext (both `0600`) are staged in sealed memfds. The runner passes only the required descriptors and uses `/proc/self/fd/N` for the executable and `pkeyutl -decap` inputs and output. Anonymous `0600` pipes bound version and decapsulation output; the runner accepts at most 512 bytes for version output and exactly 32 bytes for a shared secret. It uses no shell, a ten-second deadline per invocation, and only `OPENSSL_CONF=/dev/null`, `LC_ALL=C`, and `TMPDIR` pointing to the held workspace directory in the child environment. On early failure, it attempts to kill and reap only the direct child with a one-second wait allowance; a reap timeout reports `reference_cleanup_deadline`.

## Internal signature verification

| Selector | NIST ACVP vector set at the same commit | Selected internal AFT case |
|---|---|---|
| `--algorithm ml-dsa` | [ML-DSA-sigVer-FIPS204](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/ML-DSA-sigVer-FIPS204) | ML-DSA-44, `vsId` 42, `tgId` 8, `tcId` 107, `externalMu: false` |
| `--algorithm slh-dsa` | [SLH-DSA-sigVer-FIPS205](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/SLH-DSA-sigVer-FIPS205) | SLH-DSA-SHA2-128s, `vsId` 53, `tgId` 31, `tcId` 427 |

For these selectors, `--vectors` is the signature source root. Keep the two vector-set directories above directly beneath it, each with its pinned `prompt.json`, `expectedResults.json`, and `internalProjection.json`; retain a single `NIST-ACVP-README.md` in the root. Only the chosen directory and root notice are read. The exact byte sizes and SHA-256 pins are in `conformance.py`. The prompt supplies the public key, message, and signature; the expected `testPassed` boolean is read independently from `expectedResults.json`. The projection must corroborate the selected fields and verdict. No private key is extracted or used. The tool does not verify external-interface, context, prehash, or external-Mu cases, sign data, or validate a production key.

The public key, message, and signature use sealed descriptors with the same pinned OpenSSL runtime and limits as the ML-KEM controls. Verification uses DER SubjectPublicKeyInfo with absent parameters and `pkeyutl -verify -rawin -pubin ... -pkeyopt message-encoding:0`. The child writes no artifacts. A signature is accepted or rejected only on the exact expected exit status and output; an execution error or an unexpected response is unavailable, not a mismatch. The report uses `operation: "verification"` and adds `cases[].expected_test_passed` and `cases[].observed_test_passed` when those booleans are established.

`--flip-message` flips the low bit of the first message byte in memory without changing the signature, input files, or published expectation. It is only for signature verification; `--flip-expectation` remains ML-KEM-only. With these inputs, run the following separately (`sigcheck` uses the same reference and workspace settings as the ML-KEM controls):

```sh
sigcheck() {
  python -m pytest_pqtls.conformance \
    --vectors "$PQTLS_T21_VECTORS" \
    --reference "$PQTLS_T20_REFERENCE" \
    --reference-sha256 "$PQTLS_T20_REFERENCE_SHA256" \
    --workspace "$PQTLS_T20_WORKSPACE" "$@"
}

sigcheck --algorithm ml-dsa                       # pass, exit 0
sigcheck --algorithm ml-dsa --flip-message        # mismatch, exit 1
python -m pytest_pqtls.conformance --algorithm ml-dsa  # unavailable, exit 2

sigcheck --algorithm slh-dsa                      # pass, exit 0
sigcheck --algorithm slh-dsa --flip-message       # mismatch, exit 1
python -m pytest_pqtls.conformance --algorithm slh-dsa # unavailable, exit 2
```

In both changed-message controls the published expectation remains `true` and observation is `false`. The no-input controls above are structured negatives, not evidence that any signature was rejected.

For the full WSL gate, set `PQTLS_T20_VECTORS` to the ML-KEM directory and `PQTLS_T21_VECTORS` to the signature source root. Use the same `PQTLS_T20_REFERENCE`, `PQTLS_T20_REFERENCE_SHA256`, and `PQTLS_T20_WORKSPACE` as above, and run from the toolkit directory:

```sh
export PQTLS_T20_VECTORS PQTLS_T21_VECTORS PQTLS_T20_REFERENCE PQTLS_T20_REFERENCE_SHA256 PQTLS_T20_WORKSPACE
export PQTLS_T21_REQUIRE_LOCAL=1
python -m pytest -q -rs -p no:cacheprovider tests/test_conformance.py
```

Required-local mode fails if any of these inputs are missing; it does not skip the real ML-KEM or signature controls. Without opting into local inputs, reference tests do not supply coverage.
