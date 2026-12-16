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

## Collector 0.9.0 live NGINX run and rule suites

- **Updated** 2026-12-14. **Status** The runs were made on 2026-12-09. Since 2026-12-14 the live scenario sends requests on a resumed X25519MLKEM768 session. One step is open: it sends none on a resumed X25519 session. Collector 0.9.0 reads a new log format, `pqtls2`, whose last field says whether the TLS session was resumed. The format is opt-in: it is in `collector/examples/nginx-http-sessions.conf`, and the default example config keeps `pqtls1`. The live scenario runs both configs. When this entry was opened, the live NGINX scenario and the two Prometheus rule suites had not been run for it: the machine used for this work had no NGINX and no `promtool`.
- **What was unverified.** That NGINX writes the reuse flag as the collector expects: `.` for a full handshake and `r` for a resumed session. The earlier live run used collector 0.8.0 and the `pqtls1` format.
- **Completed evidence.** The owner approved installing the tools for one run. In WSL2, on loopback, with NGINX 1.30.8 built with OpenSSL 3.5.10, the OpenSSL 3.5.10 CLI, Rust 1.100.1 and promtool 3.16.0: the release build succeeded, the live scenario passed its four runs with 100 TLS requests and exactly 100 records each, and both rule suites passed. In a separate check on TLS 1.3 with the unbuffered log mode, for X25519 and for X25519MLKEM768, NGINX wrote `.` for a full handshake and `r` for a resumed session, and the collector counted one request under `session="fresh"` and one under `session="resumed"` for each class.
- **Still open.** This entry asked for the request on a resumed session to be added to the live scenario. On 2026-12-09 it was sent once by a one-off script instead, which is kept with the output. Since 2026-12-14 `collector/tests/smoke.py --nginx` sends two requests on a resumed X25519MLKEM768 session and fails unless the client reports both sessions as reused, so a live run catches it if the flag stops working for that class. It sends none on a resumed X25519 session. The [development queue](development-queue.md) has a row for it.
- **Procedure of the runs.** From `pytest-pqtls/`, on a host with an NGINX and an OpenSSL CLI that support X25519MLKEM768. The run of 2026-12-09 gave `--nginx` the path of the NGINX it had built.

```sh
cargo build --release --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py collector/target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

## Review of the work after 0.10.0 · paused runs

- **Updated** 2026-12-09. **Status** Cleared on 2026-12-09: the runs were made. Two of them end with failures, which are described below. A review that day asked for the runs below, because the tools they need were not installed when it was written. Nothing in the work after 0.10.0 counted as verified until they were done. Their output is not in the repository.
- **What was unverified.** Every Python test of that work under pytest itself, on any interpreter. On Python 3.15 with OpenSSL 3.5 in particular: the 9 loopback tests of `tests/test_handshake.py` that need the hybrid group, and the 3 real-server cases of `tests/test_hybrid_only_offer.py`. On Python 3.10: the statements about skipped tests in the [validation guide](../pytest-pqtls/TESTING.md). The collector's 12 unit tests and its five file scenarios with `collector/tests/smoke.py` as it is now. Whether pytest collects the suite with the 0.9.1 wheel that the validation guide installs.
- **Completed evidence.** The owner approved installing the tools for one run, and the runs were made in WSL2 the same day, under pytest 9.2.0. On Python 3.15.3 with OpenSSL 3.5.10, the four test files gave 276 passed and none skipped, and the whole suite gave 838 passed and 8 skipped, the 8 being opt-in tests. On Python 3.10.21 with OpenSSL 3.5.9, the whole suite gave 775 passed and 71 skipped, with the three skips the validation guide describes. On Python 3.12.3 with OpenSSL 3.0.13 it gave 757 passed, 68 skipped and 21 failed, three of the 21 with an error at teardown as well. Twelve of the failing tests report X25519 where they expect X25519MLKEM768, a group OpenSSL 3.0 does not have, and the release commit fails in the same 21 tests on that Python. With Rust 1.100.1 the collector's 12 unit tests and its five file scenarios passed. With the 0.9.1 wheel pytest stopped at import in eleven test files, the eleven the validation guide lists, and ran the rest: 140 passed, 51 were skipped, 33 failed and 18 more ended in an error, with exit code 1. Whether those failures are older than the work after 0.10.0 was not measured. No run failed with `invalid or future evidence timestamp`.
- **Found by the runs.** With a 0.10.0 package, seven cases of two tests in `tests/test_execution.py` failed instead of being skipped. They now carry a guard for an older package, and that run gives 590 passed, 92 skipped and none failed. The whole-suite counts for Python 3.10 and 3.12 above are from before the guard. After it, `tests/test_execution.py` alone ran again on both, and its 52 tests passed.
- **Not covered.** pytest on Windows, a Python 3.12 linked to OpenSSL 3.5, the published 0.10.0 wheel, and the release commit's own tests against the 0.9.1 wheel. The 0.10.0 package of these runs was built from the release commit.
- **Historical procedure.** From `pytest-pqtls/`, with this source tree installed, the first block ran on Python 3.15 with OpenSSL 3.5. Its two pytest commands were repeated on Python 3.12 and on Python 3.10 with `--pqtls-python=/absolute/path/to/python3.15`. The runs used `-rfEs` where the block says `-rs`, so that failures are listed too. The second block ran in a fresh environment.

```sh
python -m pip install -e '.[test]'
python -m pytest -q -rs tests/test_handshake.py tests/test_hybrid_only_offer.py tests/test_protocol_ssh.py tests/test_reporting.py
python -m pytest -q -rs -n 2 tests examples
cargo test --manifest-path collector/Cargo.toml --locked --offline
cargo build --release --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py collector/target/release/pqtls-collector
```

```sh
python -m pip install './dist/pytest_pqtls-0.9.1-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```
