# CI checks

The [GitLab deployment check](gitlab-pqtls.yml) has no inputs for a client certificate. It passes the exit code of `pqtls-check` through as the job's exit, including 3 when the server refused the client's certificate. Exit 3 comes from the `pqtls-check` of the source tree. The 0.10.1 wheel and earlier wheels do not have the `refused` result: with them the same server reads `hybrid` or `classical`. The [GitHub PR composite](../../.github/actions/pqtls-pr-check/action.yml) is a separate, offline source comparison, not a deployment or TLS check.

## Local PR gate

Use the reviewed, already-installed toolkit and its trusted Python. Supply absolute paths to distinct, non-nested baseline and candidate source checkouts and an existing trusted output directory outside both. Run from outside both checkouts. The candidate is scanned as data by `pqtls-scan`; no candidate interpreter, imports, tests, endpoint discovery or application code is used. Do not mount writable tool code into either input root or let another process rewrite the roots during the scan.

```sh
/trusted/venv/bin/python -I -m pytest_pqtls.pr_gate \
  --baseline-root=/inputs/base --candidate-root=/inputs/candidate \
  --output-dir=/trusted/artifacts
```

Each child uses the same interpreter in isolated mode, a fresh private directory outside the checkouts, and no inherited environment or stdin. The runner limits each scan to 60 seconds and 8 MiB of captured SARIF. It checks the native T07 SARIF envelope and offline v1 comparison fields, not every constraint in the public SARIF schema. Keep ordinary runner resource quotas and a job timeout as well.

| Exit | Meaning |
|---|---|
| `0` | Both scans are complete; no newly gated keys. A valid empty baseline is allowed. |
| `1` | Both scans are complete; at least one newly gated key. |
| `2` | Incomplete comparison: a missing checkout/report, nonzero producer status, scan diagnostic, malformed or unsupported evidence, unkeyed gated result, or invalid paths/comparison. This takes precedence over new findings. |

The v1 policy gates newly introduced `unresolved` source route or outbound findings with a valid `(ruleId, pqtlsFinding/v1)` key. Source-only declarations are not gated. Display lines, severity, messages and GitHub's `primaryLocationLineHash` are not comparison keys. A scan diagnostic is an operational failure, not a finding to age against a baseline. Producer status is captured separately: a parseable report from a failed scan cannot pass.

The command prints a JSON verdict summary, including `sarif_path` when it recovered a candidate report. The runner saves that report unchanged and records the step output as soon as the file closes, before running the baseline scan. A missing or invalid baseline still yields a candidate artifact if the runner can establish that output is outside both inputs. Otherwise it fails closed without scanning. Empty, malformed, or oversized capture leaves no SARIF path; cancellation or a filesystem failure can also prevent recovery.

## Calling from GitHub Actions

Use this composite from an Ubuntu job defined by a trusted caller. Pin the action and installed toolkit to reviewed code and use a protected caller workflow revision, not the PR tree. Provision clean, immutable source snapshots and verify each against its expected SHA before scanning. Do not run PR setup, persist checkout credentials, or use the PR's environment, caches, or tools. Give the scan job no secrets or repository write permissions (`permissions: {}` when snapshots are already present); if snapshot retrieval needs a scoped read, do it through the trusted caller and do not pass its credential to the scan. [GitHub secure use](https://docs.github.com/en/actions/reference/security/secure-use)

Pass `python`, `baseline-root`, `candidate-root`, and `output-dir`. The composite runs from the runner's temp directory and records `sarif_path` and numeric `verdict` before applying the verdict in a separate step. The runner's step-output file must start empty. The composite accepts process status `0` or `1` only if a fresh completion record in that file agrees and names the recorded candidate artifact; a startup error returning `1` is therefore inconclusive (`2`).

The caller owns artifact publication. This caller-only example assumes trusted preparation of the paths and an artifact publisher that the owner has already approved. Replace both pin placeholders with the appropriate immutable full commit SHAs; the example neither adopts an action dependency in the composite nor establishes publisher license approval.

```yaml
steps:
  - id: pr_gate
    uses: OWNER/REPO/.github/actions/pqtls-pr-check@REVIEWED_FULL_COMMIT_SHA
    with:
      python: /trusted/venv/bin/python
      baseline-root: /trusted/snapshots/base
      candidate-root: /trusted/snapshots/candidate
      output-dir: ${{ runner.temp }}
  - name: Save candidate SARIF even when the gate fails
    if: ${{ always() && steps.pr_gate.outputs.sarif_path != '' }}
    uses: actions/upload-artifact@OWNER_APPROVED_FULL_COMMIT_SHA
    with:
      name: pqtls-pr-${{ github.run_id }}-${{ github.run_attempt }}
      path: ${{ steps.pr_gate.outputs.sarif_path }}
      if-no-files-found: error
```

Keep the downloadable artifact independent of Code Scanning availability and gate success. Pass its exact path as an input or a quoted environment variable, not as shell source.

### Optional trusted Code Scanning upload

If enabled, a separate trusted job may use approved caller tooling to upload the artifact. It must not check out or execute PR code or artifact contents. Bind the expected repository, protected producer workflow implementation revision, run ID and attempt, scanned candidate SHA, upload ref, and immutable artifact ID or digest using trusted caller and GitHub metadata. Before upload, verify the run and the exact downloaded artifact against that binding; reject mismatches or missing provenance. The SHA and ref must describe the snapshot actually scanned (do not substitute the base commit or infer a ref from SARIF). Treat SARIF content, its filenames and any metadata it claims as untrusted data.

Only the separate uploader gets `security-events: write`, plus only applicable reads (`actions: read` for run/artifact lookup, `contents: read` if needed to verify revisions). Confirm private-repository Code Scanning entitlement separately. Skipped or failed uploads must not remove the downloadable artifact or change the scan's verdict. Hosted verification, including binding and permissions, is reserved for P2-T04. [GitHub SARIF upload](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/integrate-with-existing-tools/upload-sarif-file)
