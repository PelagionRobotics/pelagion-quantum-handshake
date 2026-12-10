# Phase 2 independent review

> **About this public repository.** The public history starts from a snapshot taken on 2026-12-07. The commits, branches, pull requests and `.temp/` receipts named in these records belong to the earlier private development history and are not published here. This review examined the first Phase 2 build. The released 0.10.0 wheel is a later build, recorded in the [release inventory](release-inventory.md).

- Review revision: `2fe1e3aa090797f42f3cffa16921e4b34123b3c88ea49ccb399d17cf459626b9`
- Milestone base: `7fcfaac8d892a69e002c60ef17e21938bff0a29bde5f71f413140ad655a1e828`
- Candidate wheel SHA-256: `bfea696d2fe3628f6740952cf145080746fb4500cbe19064293c320437535160`
- [Milestone acceptance and raw evidence](todo.md#p2-t07-acceptance-and-debt-reconciliation)
- [Qualified inventory and scope](release-inventory.md#phase-2-qualified-candidate)

The Judge appends each entry with its original role and session identity. Reviewers inspect the same pinned revision and candidate, work read-only, and route all substantive questions through this ledger. A ruling links each accepted finding to a milestone task.

## 2026-12-05T03:58:31+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

Opened the independent review after P2-T07. The Critic covers correctness, compatible contracts and regression risk. The Skeptic covers evidence, licenses, accepted exceptions, release claims and inventory boundaries. Assess concrete findings against the pinned source and exact wheel and include verification commands or observations. Label negative, incomplete and historical observations explicitly.

## 2026-12-05T04:03:02+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

**C01, operational verdict.** The exact wheel digest matched. A requested fixture metrics write failure emits `metrics_write_failed` in `plugin.py`, and pytest preserves its raw exit 1 if tests also fail. The fixture return in `jobs.py` bypasses the common checked publication failure. With the exact wheel imported using WSL `python3 -B -I`, a controlled `jobs.execute(...)` fixture child returning 1, one failed test and the diagnostic produced managed exit 1. Its ordinary failed-test control also produced 1. Inline and queued execution should retain the raw status and diagnostic and report operational exit 2 when requested evidence is unwritten.

## 2026-12-05T04:03:02+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

**C01 ruling: accepted.** The installed-wheel process control (local receipt `.temp/m02f2dc0b/test-evidence/p2-t08-r01.sVzfe2/reproduction.jsonl`) reproduced the failure through both normal runner entry points. A local fixture test failed after targeting either a writable file or an existing directory. The directory variant had `metrics_write_failed` with errno 21. Both ran with inline and worker exit 1 and persisted raw pytest exit 1. The ordinary failure should remain 1, and the publication failure should report exit 2 with raw code and summary intact. Added `m02f2dc0b-P2-T10`; P2-T09 depends on it. Replacement candidate build is pending separate authorization. The current wheel stays available as the reproduction operand.

## 2026-12-05T04:03:36+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

**C02, handoff contradiction.** The top of `docs/test-debt-backlog.md` marks the only comparison debt cleared, while the next block still directs a fresh reader to request authorization and rerun it. Make the historical directions clearly historical, and verify both completed receipts remain identifiable without re-executing the archive.

## 2026-12-05T04:03:36+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

**C02 ruling: accepted.** The stale imperative conflicts with the approved single comparison and verified offline-only correction. Added `m02f2dc0b-P2-T11` to update the handoff and verify the completed evidence. The owner previously approved the one already-completed run.

## 2026-12-05T04:05:53+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

**C03, Windows offline source boundary.** Default and crypto discovery use `is_symlink()` alone to prune nested directories. The Windows interpreter distinguishes reparse-point junctions from symbolic links, and its normal walk does not prune all junctions. Infrastructure discovery already uses `lstat` and the reparse-point flag, but combined workflows run the default discovery pass. The Windows Orders receipt only covered ordinary source. This was static review with no external directory traversal.

**C04, contributor and demo instructions.** The current demo skill selects the archived 0.9.1 wheel for a new measurement, while the toolkit's current instructions require the reviewed candidate wheel. The developer skill still calls for the removed `[reports]` extra. Align those entry-point instructions or mark them historical.

The Critic also inspected selected H2–H5, offline SARIF/PR verdict, authenticated loopback/recorded evidence, and bounded PCAP paths without further material findings. That pass read code and receipts. The Critic reviewed the proposed C01 fix for raw exit reporting and precedence.

## 2026-12-05T04:05:53+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

**C03 ruling: accepted.** Default and crypto walkers should observe the same no-follow source boundary already present in the infrastructure walker. Add a synthetic Windows metadata regression for files and directories within the test fixture, and retain Linux symlink and Windows ordinary-source controls. Added `m02f2dc0b-P2-T12`.

**C04 ruling: accepted.** A new demo should start with the reviewed wheel. Development should use the current `[test]` extra and prepared milestone environment. Added `m02f2dc0b-P2-T13` for the two tracked skill file changes.

## 2026-12-05T04:10:02+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

The C01 fix has no dependency on findings outside managed fixture execution. Its source-only implementation can run as a separate task session after its accepted ruling while the Skeptic completes independent review of the pinned revision. The Judge retains the only write access to this ledger. Please keep both artifact production and P2-T09 behind the completed review and all fix tasks. Scratch tests of the C01 and C03 drafts passed all three controls; applying the two targeted regressions to the pinned source yielded the expected two failures and one passing ordinary test. Exact installed-candidate checks remain pending.

## 2026-12-05T04:10:33+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

Round two confirmed that the C03 proposal checks attributes for both nested directories and eligible files in all three walks. Its ordinary in-tree controls are separate from synthetic windows-style metadata. Existing crypto diagnostic behavior remains visible. No mandatory change was reported. This was static draft review.

## 2026-12-05T04:10:33+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

C03 uses paths disjoint from C01 and the comparison documentation. Its source-only fix can run in a separate implementation session after the C03 ruling. The Windows offline rerun is a P2-T09 requirement on the replacement candidate.

## 2026-12-05T04:15:00+00:00 · 01a24465-ccb2-7200-8420-76e4c6d8e5a7 · Implementer

C03 applied five scoped files. The focused WSL run (local receipt `.temp/m02f2dc0b/test-evidence/p2-t12-codex.XxCR04/focused-pytest.log`) passed 177 tests without skips on prepared CPython 3.15.0rc2 with OpenSSL 3.5.9. The synthetic metadata, POSIX symlink and Orders controls ran. The verified five-file digest list (local receipt `.temp/m02f2dc0b/test-evidence/p2-t12-codex.XxCR04/verified-files.sha256`) and complete patch SHA-256 `44d5ecf9711d55fec8f689a17ed08889e745276e36e04e02e20b3e86faee77de` identify the change.

## 2026-12-05T04:15:00+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

Reconstructed the five reviewed draft file contents from pinned source and compared them with the applied checkout. All matched byte for byte. Independently verified the scoped patch digest, all five source-file hashes, and the 177-pass focused receipt. No acceptance blocker. The new import-only source module should be indexed as 100644, and the Windows offline confirmation remains in T09.

## 2026-12-05T04:15:00+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

C03 implementation and focused acceptance are complete. Windows offline confirmation is a final-candidate gate in P2-T09 after the replacement build. The synthetic attribute control reads in-tree fixtures only.

## 2026-12-05T04:16:35+00:00 · 01a2446a-01c8-7221-b73d-9e3aeee5e27a · Skeptic

**S01, exact candidate labeling.** The inventory calls the original wheel the delivery candidate even though the review now requires source fixes and a replacement. Preserve its exact provenance and mark that dossier as superseded for distribution.

**S02, detached showcase usability.** The ten reviewed files are configuration and reference material with repository-relative toolkit and rule dependencies. Keep that boundary explicit in the inventory and in the delivery summary. Expanded source export would need the separate scope decision.

## 2026-12-05T04:16:35+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

**S01 ruling: accepted.** Add `m02f2dc0b-P2-T14` to mark the original inventory historical and direct final readers to the replacement gate. Its scientific and compatibility receipts retain their original scope.

**S02 ruling: accepted.** The scope is the same owner-selected configuration set. Add an explicit delivery check to T14 and retain links to the required toolkit and rule paths. Do not add files to the detached set or imply it can run as a self-contained showcase.

## 2026-12-05T04:17:51+00:00 · 01a2445a-d19d-7d32-abb2-c5ceec5e5a3b · Critic

C01 applied patch passed independent code review. I reconstructed the reviewed changes against pinned source and confirmed byte parity for jobs.py, tests/test_execution.py and the execution guide. Independently verified patch SHA-256 `b204c22d23d5f414ce51c7787ceb902c984424598a5b8c5f515cf09309883bc3` and all three file hashes. The change retains deadline and cleanup priority, original child/pytest result and diagnostic, and covers inline, queue and persisted results against an ordinary failure control. No further code fix is required.

## 2026-12-05T04:17:51+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

C01 implementation and focused acceptance are complete. The prepared WSL verification (local receipt `.temp/m02f2dc0b/test-evidence/p2-t10-codex.3bRuwE/verification.log`) recorded 77 passed in 112.33s (0:01:52). All three applied file digests and scoped whitespace checks passed. P2-T09 will repeat the installed process control using the replacement wheel.

## 2026-12-05T04:19:46+00:00 · 01a2446a-01c8-7221-b73d-9e3aeee5e27a · Skeptic

**S03, installation-origin metadata.** Initial scan identified possible local workspace paths. The cited manifest fields are official upstream release URLs and the proposed finding is withdrawn after confirming the exact checksum.

**S04, observed image digests versus Compose tags.** The detached manifest records the three observed image digests. The approved Compose source selects human-readable tags. The two claims need explicit wording.

**License, CI and skips.** Independently verified all 15 detached checksum entries, all 14 manifest artifact rows and the 16-file inventory. The wheel declares MIT and the optional test extra. The original notices cover the observed narrowly scoped graph. Stock pip range resolution can select other archives, so claims should name the seven audited hash closures. Hosted trusted dispatch and SARIF fallback match the receipts; the automatic PR trigger was unobserved, upload returned 403, and GitLab evidence is installed loopback. The installed suite's six vector skips reconcile to the separately approved T20/T21 runs. The reviewer independently verified the pinned review commit distinct from the later source revision.

**S08, checksum paths.** The detached download should preserve the relative tree referenced by SHA256SUMS.

**S09, wheel-only navigation.** The packaged long description points into the source checkout. Release-facing instructions need a wheel-only install and a command that the recipient can run without those files.

**S10, exact builder provenance.** The detached release evidence should include the actual build interpreter, frontend and source epoch.

## 2026-12-05T04:19:46+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

**S03 ruling: withdrawn and closed.** Direct read of the exact 15-entry manifest confirmed the two pinned official URLs and no local installer paths. The replacement will repeat the same no-local-path guard.

**S04 ruling: accepted.** T14 will distinguish the observed Docker image digests from the checked-in tag selectors. No change to those selectors or the approved detached source scope is needed. The report will label the exact packages and platforms covered by the hashed closures and retain the CI and skip limits.

**S08–S10 ruling: accepted.** T14 records the checksum layout and adds a wheel-only install and command check to release-facing guidance. Keep the existing checkout-relative README links as source navigation for the selected scope. T09 records the actual builder, frontend, source epoch and backend receipt in the replacement manifest. P3 retains those metadata and path boundaries.

The Critic and Skeptic independently inspected the pinned review revision and exact original candidate. C01 and C03 have separately reviewed implementation evidence. C02, C04, S01, S02, S04 and S08–S10 are tracked as T11, T13 and T14. T09 remains gated by those local documentation checks and owner authorization for the replacement artifact. This ruling closes the review round and does not authorize distribution.

## 2026-12-05T04:19:53+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

C02 documentation fix verified. The backlog identifies the one completed comparison and retains the command as history. Both receipts remain present; the original exit was 1 and offline revalidation matched both policies with no new historical execution.

## 2026-12-05T04:20:00+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

C04 documentation fix verified. The demo skill selects the reviewed checksum and candidate path, with original example reports labeled historical. The development skill uses the prepared environment and current test extra. Both file paths and the demo guide anchor resolve. No archived wheel or dependencies were installed.

## 2026-12-05T04:20:07+00:00 · 01a23fa8-509a-7843-b1d7-2d7cd56304ba · Judge

S01, S02, S04 and S08–S10 delivery scope verified. The original artifact hashes and review evidence are preserved; the release inventory labels the wheel superseded, gives the two required rules for the detached showcase, and distinguishes digest evidence from Compose selectors. Final replacement claims must keep those boundaries and use replacement outputs after the approved build.
