# V3.1 Remote Handoff Specification

Scope: what the remote operator should hand back, and how to resume the interrupted V3 audit with V3.1 once that is
approved. Nothing in this document has been executed remotely. No remote command may be run without explicit
approval. The formal pilot is not part of this handoff.

## 0. Remote state as reported (2026-12-08, not yet verified from artifacts)

| Item | Reported |
|---|---|
| Producer | branch `fix/phase3-v3-remote-audit-20261207`, commit 528afd9e (in `KNOWN_PRODUCER_FINGERPRINTS`; compute fingerprint identical to d3d772db / 31e063d3) |
| End | 24 h batch deadline, about 13:04 Asia/Taipei, exit 124 |
| Budgets | 32 sampled: 22 complete, 1 partial, 9 not started |
| Arm checkpoints | 206 in total: 188 OK, 13 TIMEOUT, 5 design-cap skips |
| Attempts | 1 interrupted arm attempt |
| Completed-arm wall time | 23.71 h |
| Remaining arms | 77: 55 estimated at about 10.4 h, 22 unestimated |
| Audit status | NOT passed; the formal pilot has not started |

## 1. Artifacts to hand back (read-only copies plus a remote SHA-256 manifest)

Create the manifest on the remote host, before anything is copied:

```
cd /path/to/OUT_ROOT && find v2_audit logs -type f -print0 | sort -z | xargs -0 sha256sum > HANDOFF_SHA256SUMS.txt
git -C /path/to/repo rev-parse HEAD > HANDOFF_COMMIT.txt; git -C /path/to/repo status --porcelain >> HANDOFF_COMMIT.txt
docker image inspect --format '{{.Id}}' <TAG> > HANDOFF_IMAGE.txt
```

| # | Artifact | Why |
|---|---|---|
| 1 | `COST_REVIEW.md` (wherever the remote cost review was written) | The remote cost reasoning; not in git |
| 2 | `/out/v2_audit/RECOMPUTE_PROGRESS.json` | Legacy R1 prefix check; progress ledger |
| 3 | `/out/v2_audit/CHECKPOINT_INVENTORY.csv` and `CHECKPOINT_AUDIT.json` (if present) | V2 inventory and verdicts |
| 4 | `/out/v2_audit/sample_v3/` complete: `RUN_MANIFEST.json`, `RUN_LOG.json`, `checkpoints/**` (budget checkpoints, `arms/*.json`, `arms/*.attempts.json`) | Checkpoint inventory and per-arm timing (`seconds`, `peak_rss_mb`, `attempts`). This is the cost-registry input and the R2/R4/R5 subject |
| 5 | `/out/v2_audit/sample_v2/` | The sampled V2 copies, used for the R1 hash check |
| 6 | `/out/logs/v3_audit_v2.log` | Batch log, deadline evidence (exit 124) |
| 7 | `HANDOFF_SHA256SUMS.txt`, `HANDOFF_COMMIT.txt`, `HANDOFF_IMAGE.txt` | Integrity and provenance |
| 8 | Optional: the remote V2 pilot run's `checkpoints/**/*.json` (budget JSON only, no parquet) | V2 per-arm times for all 50 datasets. This is a different implementation, used as context only and kept in its own column |

Rules:
- Copy only. Never move or edit remote files.
- The handoff contains no credentials or personal data.
- Author fields from commit metadata are not copied into reports.
- Transfer channel: the user and the remote operator choose it. A git bundle or tarball is fine. The receiver checks
  `sha256sum -c HANDOFF_SHA256SUMS.txt` before any use.

Local ingestion after receipt is read-only. Run every command on a local copy, never on the original copy:
- `python -m phase3.cost_registry … --run REMOTE_V3_AUDIT=<copy>/sample_v3` moves the audited units from UNKNOWN
  to MEASURED or RIGHT_CENSORED.
- `python -m phase3.checkpoint_audit <v2 copy> <copy of v2_audit> --cache … --sample 32 --legacy-producer-commit 528afd9e --status-only`
  is a local dry check of the R1–R5 adoption on a scratch copy. The pristine copy is kept.
- Check whether the frozen sample contains a GAMETES budget (DEFECT-V31-01).

## 2. Preconditions before any remote V3.1 run (all need approval)

1. Approval to push the V3.1 branch. Nothing is pushed yet.
2. A decision on DEFECT-V31-01 (options A, B or C in `DEFECT_V31_01_DOTTED_CACHE_PATH.md`).
3. **Remote re-acceptance of the V3.1 commit.** Acceptance is commit-bound, and V3.1 changes `phase3/scheduler.py`
   (hooks), `checkpoint_audit.py` and `compare_v2_v3.py`. Run the acceptance stage with the V3.1 tests added:
   - `tests/test_phase3_v31_audit_recovery.py`
   - `tests/test_phase3_v31_stage_profile.py`
   - `tests/test_phase3_v31_cost_registry.py`
4. dc2a706 integration and ARM64 acceptance are still listed as pending. They are independent of this handoff and are
   not affected by V3.1.

## 3. Resume procedure (when approved)

The launcher change on the V3.1 branch adds a pass-through only. `run 86400` is unchanged: the 24 h batch limit and
the timeouts are not extended.

```
LEM2_AUDIT_ARGS="--legacy-producer-commit 528afd9e --status-only" docker/phase3/remote_run_v3.sh <args> audit_v2 <V2_RUN_DIR>
LEM2_AUDIT_ARGS="--legacy-producer-commit 528afd9e --workers 1"   docker/phase3/remote_run_v3.sh <args> audit_v2 <V2_RUN_DIR>
```

1. **Status-only first.**
   - Expected: exit 5 (INCOMPLETE).
   - `CHECKPOINT_AUDIT.json` shows `adoption.legacy_out = true` and `legacy_producer = 528afd9e…`, with 22 COMPLETE,
     1 PARTIAL and 9 NOT_STARTED budgets.
   - `LEGACY_STATE_INVENTORY.json` holds a SHA-256 of every pre-existing file.
   - Exit 2 means refused: the message names the rule (R1–R5), and nothing has been computed. Stop and hand the
     message back.
2. **Resume.**
   - Finished arms are loaded and never recomputed. This covers the 188 OK, the 13 finalized TIMEOUT (never retried)
     and the 5 design caps.
   - The partial budget resumes at its first unfinished arm. Its interrupted attempt is closed as
     `INTERRUPTED_UNCLASSIFIED`. Under the frozen V3 retry rule this uses that arm's single retry (see §4).
   - The 9 not-started budgets run.
   - Evidence is written per budget as each one completes.
   - `AUDIT_INTEGRITY.json` must show `pass: true`: adopted checkpoints byte-identical and attempt histories
     append-only.
3. **If the 24 h batch ends again.**
   - `timeout -s TERM -k 300` sends SIGTERM. The V3.1 scheduler stops gracefully within its 120 s
     `operator_grace_seconds`, so the running arm is closed as `OPERATOR_INTERRUPT` (no retry used) and the run
     exits 75.
   - Rerun the same command. Expected progress is about 10.4 h for the 55 estimated arms plus an unknown amount for
     the 22 unestimated ones.
4. **Exit codes.**
   - 0 COMPATIBLE
   - 1 NOT_COMPATIBLE (field difference, V3 parity stop or integrity failure)
   - 2 refused
   - 4 circuit breaker open: diagnose, then set `LEM2_DIAGNOSIS_ACK`
   - 5 INCOMPLETE: rerun
   - 6 BLOCKED: a budget job FAILED, for example on a program or I/O error. Diagnose, then add
     `--requeue-failed-jobs`, which needs approval.
   - 75 operator stop: rerun

Workers:
- `--workers 1` reproduces the sequential audit, and is the default.
- `--workers N` (bounded by the contract's 56 GiB, tier reservations and the L ≤ 4 / XL ≤ 2 caps) gave byte-identical
  science locally with 3 workers.
- Arms close to the 3,600 s cap may still behave differently under contention (review M6). Recommendation: at most
  4 workers, and only after the status-only check.

## 4. Open decisions for the user (not resolved by V3.1)

| ID | Decision | Default if not decided |
|---|---|---|
| D1 | Push V3.1 and run remote re-acceptance | Nothing is pushed; the remote stays on 528afd9e |
| D2 | DEFECT-V31-01 option A, B or C | No fix; GAMETES fails closed |
| D3 | Review M2: should an interrupted attempt whose cause is a batch-level kill consume the single arm retry? This would be a retry-policy change. | Frozen V3 rule kept. V3.1 avoids new cases through graceful SIGTERM, but a host crash or a hard `docker kill` still uses the retry |
| D4 | `--requeue-failed-jobs` when an audit run reports BLOCKED | Not used without approval |
| D5 | Audit workers (1 or ≤ 4) | 1 |
