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

## 2. Decisions (approved by the user on 2026-12-09, with conditions)

| ID | Decision | Implemented in |
|---|---|---|
| D1 | Push V3.1 and V4 to their own GitHub branches. 9abef5cc was inspected first and goes only as an ancestor of V3.1 | `VERSION_RECONCILIATION.md` |
| D2 | DEFECT-V31-01 option A: an isolated fix commit, the pre-fix baseline 95d908a6 kept, compatibility and fingerprints verified | a03c45b8 |
| D3 | A verified batch-deadline interruption does not consume an arm retry. All attempt history is kept | a12a2417 (`phase3/batch_deadline.py`) |
| D4 | A failed-job requeue needs a diagnosis and explicit approval. Finalized arm timeouts are never retried | a12a2417 (`--requeue-diagnosis`) |
| D5 | 2 audit workers first; 3 only after resource validation | `REMOTE_RESUME_RUNBOOK.md` steps 5–6 |
| D6 | V4 stays experimental until integrated acceptance, ARM64 verification and full-size performance validation | `V4_FEASIBILITY_REPORT.md` §5 |
| D7 | Private evidence bundle with a SHA-256 manifest for the handoff | closure report (local path; not in git) |

## 3. Resume procedure

See `REMOTE_RESUME_RUNBOOK.md`. Every step that computes on the remote host still needs the user's explicit
go-ahead, and none has been run. Correction to the earlier draft of this spec: the launcher argument order is
`docker/phase3/remote_run_v3.sh audit_v2 <OUT_ROOT> <V2_RUN_DIR>`.
