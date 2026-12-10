# Test debt backlog

## m02f2dc0b-P1-T23 → m02f2dc0b-P2-T03 · Installed candidate side-by-side comparison

- **Updated** 2026-12-05. **Status** Cleared in P2-T03. The one authorized side-by-side comparison returned exit 1 because of the recorded X25519 case mismatch. The corrected validator rechecked the original reports offline. The exact 0.8.0 archive and the first 0.10.0 Phase 2 build at SHA-256 `bfea696d2fe3628f6740952cf145080746fb4500cbe19064293c320437535160` (later superseded by the released wheel) matched under both loopback policies. [Consolidated release evidence](milestones/m02f2dc0b/test-evidence.md)
- **Completed evidence:** Both historical 0.8.0 loopback controls exited 0 (`match`). Both accepted `X25519MLKEM768` for the hybrid-only offer. The classical-only offer was accepted under `compatible` and rejected under `hybrid-only`. HTML and JSON only were retained. The full wheel SHA-256 was checked against the milestone pin and tracked manifest, and the staged `local_demo.py`, `shared/cloud_check.py`, and vendored wheel each passed their digest check. Receipts: `.temp/m02f2dc0b/test-evidence/m02f2dc0b-P1-T23-archived-controls.txt` and `.temp/m02f2dc0b/test-evidence/m02f2dc0b-P1-T23-staged-control-digests.txt`.
- **Historical procedure.** The third comparison used its own owner approval, the designated WSL2 checkout, group-aware CPython/OpenSSL, and the isolated installed P2-T02 overlay recorded in the [milestone's P2-T03 checkpoint](milestones/m02f2dc0b/todo.md#p2-t03-local-integration-completion). The archived 0.8.0 wheel matched SHA-256 `d0bd53619a941c110ddd6663fb47deb50b1e60c7741ea51e82b8071461da631a`. The repository retains this command as a record of the one execution.

```sh
(
  set -e
  cd "$ROOT"
  unset PYTHONPATH
  CLOUD_RUN=$(mktemp -d "$WORK/test-evidence/cloud-compare.XXXXXX")
  "$PY" "$ROOT/examples/cloud/validate_candidate_demo.py" --candidate-site "$OUT/installed" --out "$CLOUD_RUN/comparison"
)
```

The corrected offline check used the original output from that command. It matched the candidate's hybrid result against the archived check on the same owned loopback listeners under both policies. This was the side-by-side compatibility control. The provider pilot and the historical wheel's release license are separate.
