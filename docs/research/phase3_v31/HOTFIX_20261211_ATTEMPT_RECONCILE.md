# V3.1 Hotfix 2026-12-11: arm attempt history vs arm checkpoint, and git in the acceptance image

Branch `hotfix/phase3-v3.1-attempt-reconcile-20261211`, on top of V3.1 `742af3f74e0336ccd215d137010b89a252fdd779`.
Local verification only. Nothing was run on the remote host. `main`, the frozen parameters, all timeouts, the compute
fingerprint and the remote arm checkpoints are unchanged. V4 is not integrated.

## 1. The remote failure

Remote acceptance at 742af3f7, 2026-12-11, image `lem2-phase3:v31-git-20261209` (built by the operator):
491 passed, 1 failed, 29 skipped of 521.

```
tests/test_phase3_v31_audit_recovery.py::test_verified_batch_deadline_kill_does_not_consume_the_retry[True]
line 501: expected ['BATCH_DEADLINE', None], actual ['BATCH_DEADLINE']; resume returncode 0
```

The first remote round (image `lem2-phase3:v1-20261203`) had 2 collection errors because the image has no `git`.

## 2. Root cause (DEFECT-V31-02)

`phase3/runner.py` `run_budget` persists a finished arm in two steps:

```
entry["attempts"] = store.summary(control)   # taken while the attempt is still open: last class None
store.save(control, entry)                   # arm checkpoint <stem>__<arm>.json (atomic)
store.end(control, status, failure_class)    # closes the attempt in <stem>__<arm>.attempts.json
```

A kill between `save` and `end` leaves a **complete arm checkpoint next to an attempt still `STARTED`**. On resume
the runner loads that arm and never touches its attempt again. The scheduler, which closes a killed job's open arm
attempts, then labelled the *finished* arm as interrupted (`BATCH_DEADLINE`, `KILLED_UNATTRIBUTED`, ...). The
attempt history contradicted the checkpoint: the arm says OK, its only attempt says interrupted.

The failing test killed the audit at an arbitrary moment (after the 2nd arm-attempt file appeared). On an idle host
the kill landed mid-arm (expected history `[BATCH_DEADLINE, None]`); on the remote host the arm had already been saved
(`[BATCH_DEADLINE]`, the defect). The test was nondeterministic and the code was wrong for the second case.

Same window, other paths:
- pre-V3.1 legacy OUT (528afd9e runner): such an attempt stayed `STARTED` forever, or was closed as
  `BATCH_DEADLINE` by the D3 operator record;
- a job ending with a program error inside the window: the attempt stayed `STARTED`.

### Deterministic reproduction

`tests/_fault/sitecustomize.py` (test-only; active only when a test sets both `LEM2_TEST_FAULT` and puts
`tests/_fault` on `PYTHONPATH`) freezes the job process with SIGSTOP right after the n-th `ArmStore.save`
(`after_save`) or `ArmStore.start` (`after_start`), and the test SIGKILLs the frozen groups: the kill lands exactly at
that point. `test_deadline_kill_at_deterministic_points[point × verified]` replaces the timing-based test.

On the unfixed code (742af3f7 + test only): `after_start` 2/2 pass, `after_save` 2/2 **fail** with the remote's
symptom (the arm's only attempt `ENDED / INTERRUPTED / BATCH_DEADLINE` while its checkpoint says `OK`).

## 3. Fix

New module `phase3/attempt_reconcile.py` (bookkeeping only; not in `COMPUTE_GLOBS`; the compute fingerprint stays
`5012baf2…`). An open attempt is closed **from its own checkpoint** when all of these hold:
- the last attempt is `STARTED`;
- the arm checkpoint exists and parses, and its `entry.attempts` summary has `n` = number of attempts and `None` as
  the last class, i.e. it was written by this very attempt;
- attempt identity: its number equals its position, and it belongs to the job being reconciled (pre-V3.1: to no
  job);
- checkpoint identity: the checkpoint's `arm` is this arm and its run `ident` is non-empty and equal to that of every
  other arm checkpoint of the same budget;
- the checkpoint's recorded history of the earlier attempts equals the attempts file (classes[:-1]);
- integrity: the SHA-256 recorded is of the very bytes checked, re-verified (with the attempts file) right before
  the write. Any failed condition writes nothing.

It is then closed exactly as `ArmStore.end` would have closed it: outcome = the entry's status, failure class = the
entry's class (`None`, or `ARM_TIMEOUT` etc. for a finalized arm). The real end time was never recorded and is not
reconstructed: no file mtime is used; `ended_utc` is the reconciliation time, stated in `detail.ended_utc_source`.
`detail` records the checkpoint name and SHA-256, `end_unrecorded: true` and the class of the kill
that hit the job. Nothing is recomputed, no attempt is added, no closed attempt is rewritten. Otherwise the attempt is
left to the existing interruption path unchanged.

Call sites, always **before** the interruption close:
- `scheduler._classify` (reap), for every non-zero exit, `PROGRAM_ERROR` and `PARITY_STOP` included;
- `scheduler._recover_running` (restart after a kill of the scheduler itself; the orphan is dead first);
- `checkpoint_audit` legacy adoption (`audit_state.reconcile_legacy_attempts`, before
  `close_legacy_deadline_attempts`), class `PRE_V31_UNRECORDED`.

Effect on retries: a reconciled attempt carries the arm's own class, none of which is retryable, so no retry is used,
and a kill at an arm boundary no longer counts as an unattributed job interruption. The job-level kill itself stays on
record (job attempt class, circuit breaker for `KILLED_UNATTRIBUTED` / OOM, tier bump for memory kills).

## 4. Git in the acceptance environment, and the skipped tests

`docker/phase3/Dockerfile.v31`: `lem2-phase3:v1-20261203` + `git=1:2.39.*` from Debian bookworm, nothing else.
Built locally as `lem2-phase3:v31-git-20261211`: `git=1:2.39.5-0+deb12u3`; `pip freeze` identical to the base.
The launcher (`docker/phase3/remote_run_v3.sh`):
- defaults to that image; `safe.directory=/work` for the read-only checkout owned by another uid;
- mounts the git directory read-only when the checkout is a `git worktree` (found locally: without it git fails in
  the container);
- acceptance preflight: refuses (exit 2) if the image is missing, has no git, or git does not see `$COMMIT`;
- runs the tests with `-rs` (skip reasons in `logs/v3_tests.log`) and `LEM2_REQUIRE_GIT=1`, which turns a missing git
  into a failure (`test_git_is_available_where_acceptance_requires_it`) instead of silent skips;
- the 2 former collection errors are now skips with a reason when git is absent outside acceptance.

Skips, measured in the container exactly as the launcher runs the acceptance tests (526 tests at this branch):

| Where | Tests | Skipped | Reason |
|---|---|---|---|
| Container, empty `/out/cache` | 526 | 51 | 26 host path, 15 + 4 + 3 + 1 openml_1480 cache, 1 GAMETES probe cache, 1 OOM drill |
| Container, populated `/out/cache` (as the remote) | 528 | **28** | **26** `tests/test_phase3.py` (fixed host path `/home/user/lem2_runs/protocol_compare_20261128/checkpoints`, never mounted), **1** GAMETES end-to-end load (`LEM2_V31_PROBE_CACHE` not set), **1** OOM drill (only in the `oom_drill` stage) |
| Local venv, full Phase 3 suite | 528 | 2 | OOM drill; `test_git_is_available_where_acceptance_requires_it` (runs only with `LEM2_REQUIRE_GIT=1`, i.e. in acceptance) |

(The container counts differ by 2 because the two reap-path scheduler tests were added between the two runs.)

The remote run (521 tests at 742af3f7) reported **29** skipped without reasons (no `-rs`). Its openml_1480
cache-dependent tests ran (otherwise 23 more would have been skipped), so 28 of its 29 are the structural skips above.
The 29th cannot be identified from a count. Candidates: `test_declared_equivalence_is_exactly_the_loader_path_change`
(skips when the pre-fix commit 95d908a6 is missing, e.g. a shallow clone) or a cache-gated test whose file is absent
from the remote `/out/cache`. The launcher now runs with `-rs`, so the next remote acceptance prints every reason;
the expected set is exactly the 28 above.

Coverage that the remote acceptance cannot provide, and where it is verified instead:
- `tests/test_phase3.py` (26): read a fixed host path of the original V2 baseline cache; never mounted in the
  container. Run locally (full suite, below).
- GAMETES end-to-end load (1): needs `LEM2_V31_PROBE_CACHE`. Run locally; the dotted-name path rule itself is
  covered remotely by the unit tests of the same file.
- OOM drill (1): only in the dedicated `oom_drill` stage (1 GB container), by design.

## 5. Legacy deadline runbook (step 2) corrections

`REMOTE_RESUME_RUNBOOK.md` step 2 (revised again before the push, 2026-12-11):
- decided by attempt **state** from the step 1 copy; **no file mtime is used** as a deadline end time (neither the
  live log, nor its copy, nor a checkpoint);
- the reported 12/08 state (F2G `ENDED / OPERATOR_INTERRUPT`) needs **no record**: `OPERATOR_INTERRUPT` is not
  retryable, so no retry is used; no `BATCH_DEADLINES.jsonl` is created to complete the procedure
  (`test_legacy_operator_interrupt_uses_no_retry_and_needs_no_deadline_record`);
- a `STARTED` attempt without checkpoint: stop; a record only with the user's approval and an attested end-time
  source, exit 124 or 137; otherwise it uses its retry, on record.
Step 3 builds and checks the git image before acceptance.

## 6. Tests

Final, at the pushed tree (after the pre-push tightening). The earlier runs at 86d89510 are kept as evidence too.

| Run | Result | Log (`evidence/tests/`) |
|---|---|---|
| Reproduction on the unfixed code (742af3f7 + new test) | `after_save` 2 failed (remote symptom), `after_start` 2 passed | §2 |
| Reap-path tests on the unfixed scheduler | 2 failed | — |
| Deterministic kill-point tests, 3 repeats | 4 passed × 3 | `hotfix_prepush_20261211.log` |
| Full Phase 3 suite, local venv (9 files) | **527 passed, 2 skipped** (OOM drill; require-git check, acceptance only), 10 min 56 s | `full_suite_tests_phase3_hotfix_prepush_20261211.log` |
| Acceptance test files in `lem2-phase3:v31-git-20261211`, `--network none`, read-only `/work`, `LEM2_REQUIRE_GIT=1` | **501 passed, 28 skipped** (structural, §4), 0 failed, 14 min | `container_acceptance_files_hotfix_prepush_20261211.log` |
| Protected paths vs 742af3f7 (`roughset`, `fedrs`, `harness`, `phase3/config.py`, `runner.py`, `armstore.py`, `loader.py`, `exec_config.py`, `phase3/remote`, `phase3/data`) | no difference | `hotfix_prepush_20261211.log` |
| Compute fingerprint | `5012baf2…`, unchanged | same |
| At 86d89510 (before the pre-push tightening) | local 526 passed / 2 skipped; container 500 passed / 28 skipped | `*_hotfix_20261211.log` |

Not run: the 6 h `acceptance_v3` stage and the OOM drill container (unchanged; they run in the remote re-acceptance).

## 7. Independent reviews

Two separate reviewer agents read the code without the author's conclusions; both found 0 CRITICAL and 0 HIGH. All
findings and their dispositions: `evidence/review/HOTFIX_20261211_CODE_REVIEW.md`.
- Review 1 (whole diff): APPROVE; 5 MEDIUM and 3 LOW fixed, the rest accepted with reasons.
- Review 2 (tightened evidence rule, adversarial): no way found to close an interrupted or unrelated attempt; write
  failure and malformed file now mean "not reconciled" (fixed); concurrent writers on one arm documented as a limit
  (binding would change `runner.py`, inside the frozen fingerprint).

## 8. Not done (out of scope or needs authorization)

Remote deployment, re-acceptance, the audit resume, the formal pilot; V4 integration; V5; `dc2a706` / ARM64.
