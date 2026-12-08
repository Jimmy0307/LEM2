# LEM2 Phase 3 — V3.1 Audit Recovery & Performance Engineering: Development Log

Branch `research/phase3-v3.1-audit-recovery-20261209`, local only and not pushed. It is based on c4750d30, the
local merge of the remote audit fix 528afd9e and the local benchmark evidence 9abef5cc.

The V4 experiment is on a separate branch, `experiment/v4-lem2-bitset-20261209`, in worktree `/home/user/lem2_v4exp`.

Constraints followed:
- no remote operation;
- no audit restart and no pilot;
- `main` unchanged;
- the frozen `roughset/`, `fedrs/`, `harness/` and `phase3/config.py` are byte-identical (diff check in §6);
- no change to the research definition;
- no push.

## 1. P0 — Repository reconciliation

- **Remote branch.** `fix/phase3-v3-remote-audit-20261207` was fetched with an explicit refspec. Its head is
  528afd9e. Compared with 31e063d3 (pushed V3) and d3d772db (accepted local baseline):
  - 528afd9e changes only the audit and remote-launcher files.
  - The compute fingerprint is identical across the three commits. It is the SHA-256 over the frozen sources,
    `phase3/data/FROZEN_SOURCES_186.json` and the Phase 3 compute modules: `db0cbf67…` (V3.1 definition; it was
    `9bf2aabe…` before the review fix L4).
  - `tests/test_phase3_v31_audit_recovery.py` recomputes the fingerprint from git for all three commits.
- **Preserved.** All branches, tags, frozen parameters and evidence. Nothing was deleted or rewritten.
- **New branch.** `research/phase3-v3.1-audit-recovery-20261209`.
- **Remote artifacts** (COST_REVIEW.md, checkpoint inventory, progress ledger, arm timings): **not obtained.** They
  need an authorized handoff, specified in `REMOTE_HANDOFF_SPEC.md`. This is the one P0 item that is BLOCKED.

## 2. P1 — Non-destructive audit recovery

Reason for the work: the pre-V3.1 `checkpoint_audit` removed `sample_v2` and `sample_v3` with `shutil.rmtree` at
start. A rerun after the deadline would have deleted 23.71 h of arm results.

Implementation:
- `phase3/audit_state.py`
- `phase3/audit_exec.py`
- `phase3/checkpoint_audit.py` (rewritten flow)
- small behaviour-preserving hooks in `phase3/scheduler.py` and `phase3/compare_v2_v3.py`

Behaviour:
- **Nothing is deleted.**
  - The sample is frozen in `AUDIT_SAMPLE_MANIFEST.json` (seed, pool hash, ordered budgets with V2 SHA-256) and
    re-derived and checked on every invocation (R1). It is never resampled or replaced, and timed-out budgets stay
    in the sample.
  - `AUDIT_ATTEMPTS.jsonl` is an append-only invocation ledger. It records START, COMPUTE_BEGIN, REQUEUE and END
    events. When a killed invocation left no END record, ENDED_UNRECORDED is written instead.
  - `history/<attempt>/` keeps every report before it is rewritten.
- **V3 results are reused only under rules R1–R5** (docstring of `audit_state.py`): sample, run, compute, arm and
  budget identity.
  - An OUT written by the pre-V3.1 audit is adopted only when the operator declares its producer commit
    (`--legacy-producer-commit 528afd9e`) and that commit's fingerprint equals this code's.
  - The first adoption writes `LEGACY_STATE_INVENTORY.json` (SHA-256 of every file).
- **Resume.** The audit reuses the V3 runner's arm-level resume. Finished arms (OK, or finalized RESOURCE_BLOCKED
  such as TIMEOUT) are loaded and never recomputed or retried. A partial budget resumes at its first unfinished arm.
  Interrupted attempts are kept and closed, never rewritten. `AUDIT_INTEGRITY.json` proves that adopted checkpoints
  are byte-identical and that attempt histories are append-only.
- **Evidence and statistics.** Per-budget comparison evidence is written as soon as each budget completes
  (`budget_evidence/`). The report gives separate statistics for completion, scientific success, parity and resource
  failures.
- **Exit codes:**
  - 0 COMPATIBLE;
  - 1 NOT_COMPATIBLE;
  - 2 refused;
  - 5 INCOMPLETE;
  - 6 BLOCKED;
  - 4 circuit breaker;
  - 75 operator stop.

  There is no automatic retry of finalized timeouts. `--requeue-failed-jobs` is an explicit, recorded operator
  decision.

## 3. P2 — Resource-aware audit execution

- **Scheduler reuse.** The sampled budgets run as budget-level jobs of the existing V3 scheduler, with its memory
  tiers, admission control, RSS guard, OOM circuit breaker, operator stop, job ledger and orphan recovery.
- **Workers and timeouts.** `--workers 1`, the default, reproduces the sequential audit. `--workers N` is bounded by
  the contract's memory budget and tier caps. A lower `--memory-budget-gib` may be given, a higher one is refused.
  No timeout is extended.
- **What stays fixed.** F3 and F4 stay independent arms with their parity checks. Sample identities and parameters
  are unchanged.
- **Tests** (`tests/test_phase3_v31_audit_recovery.py`, 9 passed). Fixture: a COMPATIBLE V2 run of one task, 4
  orderings and 8 sampled budgets.
  - **Sequential vs parallel vs interrupted runs.**
    - The three modes compared: `--workers 1`; `--workers 3 --order cost_desc --memory-budget-gib 6`; and
      stop-after-3-jobs then resume.
    - They give identical science and identical evidence.
    - Finished arms keep their SHA-256 and their attempt histories. The resume test passes in all three.
  - **Batch deadline** (SIGTERM and SIGKILL of the whole audit, then resume).
    - SIGTERM gives exit 75 and INCOMPLETE. SIGKILL gives ENDED_UNRECORDED.
    - Every interrupted arm attempt is kept, closed and later completed, and the killed job is on record.
  - **Legacy partial audit adoption.**
    - Setup: an OUT written by the pre-V3.1 code path, with a TIMEOUT arm and a SIGKILLed arm.
    - It is refused without `--legacy-producer-commit` or with an unknown commit, and adopted with 528afd9e.
    - The finalized TIMEOUT stays byte-identical with 1 attempt, never retried. The killed arm's history is
      `[INTERRUPTED_UNCLASSIFIED, ok]`.
    - Statistics report `V2_OK->V3_BLOCKED: 1`.
  - **Refusals.** Each of these exits 2 before any report or copy is written, and leaves the state unchanged: R1
    (other seed), R1 (tampered copy), R4 (foreign arm), memory above the contract, and a duplicate invocation (lock).
  - **Review H1.** An invocation from another checkout (fingerprint differs) is refused and does not lock the OUT.
    Status-only never records a producer.
  - **Review H2.** A FAILED job (corrupted cache) gives BLOCKED (exit 6). It is not retried silently, even after the
    cache is repaired. `--requeue-failed-jobs` resumes it and keeps the attempt history.
  - **Review M4.** Checkpoints without `RUN_MANIFEST.json` are refused. A budget checkpoint from another execution
    mode is refused (R5).

## 4. P3 — Stage-level observability

`phase3/stage_profile.py`, `phase3/stage_report.py` and `phase3/stage_bench.py`; results in
`STAGE_PROFILING_REPORT.md`.
- **Coverage.** All 12 requested stages are timed (wall, CPU, self time) with peak RSS. Timed-out, interrupted and
  killed stages are recorded too.
- **Overhead.** 1.2–2.0% wall on real data. Profiled checkpoints are identical (238 fields, 0 differences).
- **Finding.** On the long-tail budgets, LEM2 induction takes 76–92% of arm wall time at k ≥ 12, and 40–48% at k = 6
  on the full-size datasets, where greedy reduct takes 12–24%.
- **Tests.** 3 passed.

## 5. P4 — Computational budget

`phase3/cost_registry.py`; results in `COMPUTATIONAL_BUDGET_REGISTRY.md`.
- **Inputs.** The 20 small DATASET50 members were fetched and hash-verified locally for engineering cost probes
  only. 19 of them were measured, one task each, plus two tasks of other protocols.
- **Evidence classes.** Measured, estimated, right-censored, design-cap and unknown costs are kept apart. Subsample
  and V2 times are never used as V3 full-data costs.
- **Scheduling replay.** The contract's job grouping and admission are replayed exactly. Result: the L-tier cap makes
  ≈ 18.6–18.8 h a lower bound for the pilot's makespan, whatever the number of workers. Six wide, unmeasured datasets
  (3 S tier, one job per task; 3 M tier, one job per ordering) are the long-tail risk against the 48 h job timeout.
- **Tests.** 4 passed.

## 6. P5 — V4 feasibility

Separate branch `experiment/v4-lem2-bitset-20261209` (8a6816ea); see `V4_FEASIBILITY_REPORT.md`.
- **Bitset LEM2.** An exact transcription of the frozen LEM2 on int bitmaps.
- **Equivalence.**
  - 410 equivalence tests pass, including exception parity with the frozen code.
  - In shadow mode, 4,008 of 4,008 real pipeline LEM2 calls give identical rules.
  - 8 of 8 replace-mode budgets have checkpoints identical to V3.
- **Speed.**
  - LEM2 is 7.8–25.9× faster per call (median) on 10k–100k rows at k = 12–16.
  - It is 3.0–3.7× faster at full size with k = 6.
  - End to end, one budget runs 1.2–6.2× faster.
  - No claim is made beyond the tested sizes.
- **Intra-model parallelism.** Assessed only; recommended against before the remote evidence arrives.
- **Adoption.** Not adopted, which would be decision D6.

## 7. Defect found: DEFECT-V31-01

`phase3/loader.load_cached` uses `Path.with_suffix`, so `PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1` (a
DATASET50 member) and 5 reserve datasets can never load. The failure is closed: LOAD_FAILED, PROGRAM_ERROR.
- Reproducer: strict xfail.
- Fix: verified out of tree, **not applied**, because it changes the compute fingerprint. Decision D2 in
  `REMOTE_HANDOFF_SPEC.md`.

Details: `DEFECT_V31_01_DOTTED_CACHE_PATH.md`.

## 8. Independent review

A code-reviewer agent did a static read-only review of 0674ea55. It found 0 CRITICAL, 2 HIGH, 6 MEDIUM and 3 LOW
issues.

| Finding | Fix |
|---|---|
| H1: R3 self-poisoning by refused invocations | Fixed: COMPUTE_BEGIN ledger event |
| H2: a FAILED job is unresumable | Fixed: BLOCKED status, exit 6, `--requeue-failed-jobs` |
| M1: refusal exit code | Fixed: exit 2 |
| M3: legacy RUN_LOG overwritten | Fixed: archived |
| M4: checkpoints without a manifest; contract and execution mode not checked | Fixed |
| M5: orphan runner | Fixed: `/proc` scan refuses |
| M6: `--workers 0` | Fixed: must be ≥ 1 |
| L2: refusal wrote reports first | Fixed: all checks run before any write |
| L3: parquet copy not atomic or verified | Fixed |
| L4: fingerprint did not cover the frozen source metadata | Fixed |
| L1: status-only semantics | Documented |
| M2: batch kills consume the arm retry | Not changed: retry policy, decision D3. Mitigated by the launcher's graceful SIGTERM (120 s grace < 300 s kill-after) |

All fixes are in commit db10c475.

## 9. Commits (local)

| Commit | Content |
|---|---|
| 0674ea55 | P1–P3 implementation and tests |
| db10c475 | review fixes, DEFECT-V31-01 reproducer |
| f560b4a3 | computational budget registry |
| (next) | documentation, evidence, launcher pass-through |
| 8a6816ea (experiment branch) | V4 bitset LEM2 and shadow harness |

Full local suite after all changes: `tests/test_phase3*.py` gives **511 passed, 1 skipped, 1 xfailed** (7 min 41 s).
- The skip is the kernel-OOM drill, which only runs in a memory-limited container.
- The xfail is the DEFECT-V31-01 reproducer.

Local environment incidents: WSL stopped unexpectedly twice during this work.
- **About 02:11.** The stage benchmark had just started. It was rerun with a resumable plan: partial run directories
  were moved aside, never mixed in.
- **About 02:35.** No job was running. WSL hung for about 15 minutes and then rebooted.

No repository state was lost either time. Later long runs used a Windows keep-awake helper.
