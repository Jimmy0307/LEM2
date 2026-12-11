# V3.1 Remote Resume Runbook: the 2026-12-08 partial V3 audit

Status: **prepared, not executed.** None of the steps below has been run on the remote host.

Hotfix 2026-12-11 (branch `hotfix/phase3-v3.1-attempt-reconcile-20261211`, see `HOTFIX_20261211_ATTEMPT_RECONCILE.md`):
- the code to run is now the **hotfix tip**: it fixes the attempt-history defect found by the remote acceptance run of
  2026-12-11 and makes git part of the acceptance image;
- step 2 is corrected: decided by attempt state, no file mtime used, no record when no `STARTED` attempt is
  left (the reported 12/08 state);
- step 3 builds the git image `lem2-phase3:v31-git-20261211` first.
On 2026-12-11 the remote host already ran the V3.1 tests at 742af3f7 (`lem2-phase3:v31-git-20261209`, built by the
operator). If that run used `$OUT_ROOT`, it appended to `logs/v3_tests.log` only; it stopped at the failing test, so
`acceptance_v3/` was not rewritten. Step 1 is still required and still comes first.

- Steps 1 and 2 compute nothing and may be done as soon as the user says so. Step 1 only copies; step 2 reads
  the copy and normally writes nothing (an operator record only with the user's explicit approval).
- Steps 3 onwards **start computation on the remote host**. They require the user's explicit go-ahead for each step.
  Approval of the V3.1 design (D1–D7, 2026-12-09) is not approval to run it.
- The formal pilot, the 42-seed run and any change to `main` are out of scope.

Fixed facts:
- The code to run is the tip of branch `hotfix/phase3-v3.1-attempt-reconcile-20261211` (on top of V3.1 742af3f7).
  The hotfix report gives the exact SHA (`<V31_TIP>` below). The code commits are listed in `VERSION_RECONCILIATION.md`.
- The compute fingerprint is `5012baf2f47ac7477de7783620cb0e79301f451b58dbd88267d6f2d1552fbde1`. It is declared
  equivalent to `db0cbf67…`, the 528afd9e producer of the partial audit, for the DEFECT-V31-01 loader fix only.
- Limits are unchanged: `run 86400` (24 h batch), arm timeout 3,600 s, job timeout 172,800 s, operator grace 120 s.

Variables used below (set them on the remote host):

```
REPO=/path/to/LEM2           # the remote clone used for 528afd9e
OUT_ROOT=/path/to/out        # the OUT root of the 12/08 audit: it contains v2_audit/, logs/, cache/
V2_RUN_DIR=/path/to/v2_run   # the archived V2 pilot run (mounted read-only by the launcher)
TAG=lem2-phase3:v1-20261203  # image tag used on 12/08 (step 1 records its ID; steps 3+ use the git image below)
```

## Step 1: preserve and hand back the 12/08 state (copy only, before any V3.1 command)

V3.1 writes into `$OUT_ROOT/v2_audit`: inventory, archived reports and closed attempts. A pristine copy must exist
first. The older launcher also **overwrote** `logs/v3_audit_v2.log` on every run; the V3.1 launcher appends instead.

```
HAND="$(dirname "$OUT_ROOT")/lem2_handoff_20261208_v3_audit"     # outside OUT_ROOT and outside the repo
mkdir -p "$HAND"
cp -a "$OUT_ROOT/v2_audit" "$OUT_ROOT/logs" "$HAND/"
[ -d "$OUT_ROOT/acceptance_v3" ] && cp -a "$OUT_ROOT/acceptance_v3" "$HAND/"
cp -a /path/to/COST_REVIEW.md "$HAND/"                             # wherever the remote cost review was written
{ git -C "$REPO" rev-parse HEAD; git -C "$REPO" status --porcelain; } > "$HAND/HANDOFF_COMMIT.txt"
docker image inspect --format '{{.Id}}' "$TAG" > "$HAND/HANDOFF_IMAGE.txt"
( cd "$HAND" && find . -type f ! -name HANDOFF_SHA256SUMS.txt -print0 | sort -z | xargs -0 sha256sum > HANDOFF_SHA256SUMS.txt )
tar --sort=name --owner=0 --group=0 -czf "$HAND.tar.gz" -C "$(dirname "$HAND")" "$(basename "$HAND")"
sha256sum "$HAND.tar.gz" > "$HAND.tar.gz.sha256"
```

Send `$HAND.tar.gz` and `$HAND.tar.gz.sha256` through the private channel the user chooses. Do not use the public
GitHub repository. The receiver runs `sha256sum -c` on both the tarball and `HANDOFF_SHA256SUMS.txt` before use.

What it must contain:
- `COST_REVIEW.md`;
- `v2_audit/RECOMPUTE_PROGRESS.json`, `CHECKPOINT_INVENTORY.csv` and `CHECKPOINT_AUDIT.json` if present;
- `v2_audit/sample_v3/**`, including `arms/*.json` and `arms/*.attempts.json` (the arm timings);
- `v2_audit/sample_v2/**`;
- `logs/v3_audit_v2.log`;
- the commit, image and hash files.

## Step 2: open arm attempts of the 12/08 audit (decision D3; normally nothing to write)

When V3.1 adopts the 12/08 OUT, an arm attempt is handled by its **state**, never by a time stamp:
- `ENDED` with `OPERATOR_INTERRUPT` (the 528afd9e runner caught the deadline SIGTERM and closed it): kept as is.
  `OPERATOR_INTERRUPT` is not retryable (`armstore.RETRYABLE`), so it uses **no retry**; the arm runs again as
  attempt 2. This is the reported state of the 12/08 open arm (F2G).
- `STARTED` and its arm checkpoint was already written: closed from that checkpoint (hotfix 2026-12-11), arm reused.
- `STARTED`, no checkpoint, no deadline record: closed as `INTERRUPTED_UNCLASSIFIED`, which uses the arm's retry.

2a. List every arm whose last attempt is not a normal end, **from the step 1 copy** (read-only):

```
python3 - "$HAND/v2_audit/sample_v3" <<'PY'
import json, sys, pathlib
for p in sorted(pathlib.Path(sys.argv[1]).glob("checkpoints/*/arms/*.attempts.json")):
    a = json.load(open(p))
    last = a[-1] if a else {}
    if last.get("state") == "STARTED" or last.get("failure_class") in ("OPERATOR_INTERRUPT", "INTERRUPTED_UNCLASSIFIED"):
        ck = p.with_name(p.name[:-len(".attempts.json")] + ".json")
        print(p.name, last.get("state"), last.get("failure_class"), "job=" + str(last.get("job_id") or "-"),
              "checkpoint-written" if ck.exists() else "no-checkpoint")
PY
```

2b. Decide from that list:
- **No `STARTED` line** (expected: F2G shows `ENDED OPERATOR_INTERRUPT`): write **nothing**. Do not create
  `$OUT_ROOT/BATCH_DEADLINES.jsonl` and do not add a record to complete the procedure. Go to step 3.
- `STARTED ... checkpoint-written` only: write nothing; the hotfix closes it from the checkpoint.
- `STARTED ... no-checkpoint`: **stop and hand the list to the user.** A deadline record for it may be written only
  with the user's explicit approval, and only with an end time from an independent, attested source (for example
  the operator's terminal record of when the batch was started, plus the 86,400 s limit). **No file mtime is
  evidence** of the deadline end: not of `logs/v3_audit_v2.log`, not of its step 1 copy, not of any checkpoint
  (copies, archives and later appends all change or preserve mtimes arbitrarily). Without such a source, write
  nothing; the attempt then uses its one retry, which the attempt history records.

If a record is approved, it has this form (one line; `ENDED_UTC` and `ENDED_UTC_SOURCE` from the attested source,
`RC` 124 or 137 as confirmed; any other `rc` is ignored by `batch_deadline.read_log`):

```
printf '{"source":"OPERATOR_FROM_LAUNCHER_LOG","label":"v3_audit_v2","rc":%d,"ended_utc":"%s","ended_utc_source":"%s","launcher_log_sha256":"%s","approved_by":"%s"}\n' \
  "$RC" "$ENDED_UTC" "$ENDED_UTC_SOURCE" "$(sha256sum "$HAND/logs/v3_audit_v2.log" | cut -d' ' -f1)" "$APPROVED_BY" \
  >> "$OUT_ROOT/BATCH_DEADLINES.jsonl"
```

Finalized arms (the 13 TIMEOUT and 5 design caps) are never touched or retried in any case.

## Step 3: check out V3.1 and re-accept it (needs the user's go-ahead)

```
git -C "$REPO" fetch origin hotfix/phase3-v3.1-attempt-reconcile-20261211
git -C "$REPO" checkout --detach <V31_TIP>
test "$(git -C "$REPO" rev-parse HEAD)" = "<V31_TIP>" && test -z "$(git -C "$REPO" status --porcelain)" && echo OK
# the acceptance image: the 12/08 image + git only (identical pip freeze); the launcher uses it by default
docker build --build-arg BASE=lem2-phase3:v1-20261203 -t lem2-phase3:v31-git-20261211 \
  -f "$REPO/docker/phase3/Dockerfile.v31" "$REPO/docker/phase3"
diff <(docker run --rm lem2-phase3:v1-20261203 pip freeze) <(docker run --rm lem2-phase3:v31-git-20261211 pip freeze) \
  && docker run --rm lem2-phase3:v31-git-20261211 cat /opt/phase3-lock/git-version.txt
docker/phase3/remote_run_v3.sh acceptance "$OUT_ROOT" "$V2_RUN_DIR"
```

The acceptance stage refuses (exit 2) if the image has no git or git cannot read the checkout at `<V31_TIP>`.
A clone made with `git worktree` works: the launcher mounts its git directory read-only. Expected test summary in
`logs/v3_tests.log`: no failures, and every `SKIPPED` line one of the reasons listed in
`HOTFIX_20261211_ATTEMPT_RECONCILE.md` §4 (the OOM drill always; the cache-dependent tests only if `$OUT_ROOT/cache`
lacks the acceptance datasets).

The acceptance stage now includes the four `tests/test_phase3_v31_*.py` files.
- The batch limits are unchanged: 7,200 s for the tests and 21,600 s for acceptance.
- Expected result: exit 0 and an `ACCEPTANCE_PASS` record for `<V31_TIP>`.
- Anything else: stop and hand back `logs/v3_tests.log` and `logs/v3_acceptance.log`.

## Step 4: status-only check (computes nothing)

```
LEM2_AUDIT_ARGS="--legacy-producer-commit 528afd9e --status-only" \
  docker/phase3/remote_run_v3.sh audit_v2 "$OUT_ROOT" "$V2_RUN_DIR"; echo "exit=$?"
python3 - "$OUT_ROOT/v2_audit/CHECKPOINT_AUDIT.json" <<'PY'
import json, sys, collections
r = json.load(open(sys.argv[1]))
print("status", r["status"], "| legacy", r["adoption"]["legacy_out"], r["adoption"].get("legacy_producer", "")[:8],
      "| equivalences", r["adoption"].get("declared_equivalences_used"))
print("budgets", collections.Counter(b["state"] for b in r["budget_states"]), "| integrity", r["integrity"]["pass"])
PY
```

The check passes only if all of these hold:
- exit 5 (INCOMPLETE);
- status `INCOMPLETE`, `legacy_out` true and `legacy_producer` 528afd9e;
- equivalences `['DEFECT-V31-01 loader cache path']`;
- budgets: 22 COMPLETE, 1 PARTIAL, 9 NOT_STARTED (the reported 12/08 state);
- integrity true;
- `v2_audit/LEGACY_STATE_INVENTORY.json` exists.

Exit 2 means a compatibility rule (R1–R5) refused the state. The message names the rule and nothing was computed.
Stop and hand back stderr and `AUDIT_ATTEMPTS.jsonl`.

Also check whether the frozen sample contains a GAMETES budget, with `grep -c GAMETES
"$OUT_ROOT/v2_audit/AUDIT_SAMPLE_MANIFEST.json"`. If it does, that budget is computed with the fixed loader.

## Step 5: resume with 2 workers (decision D5; needs the user's go-ahead)

```
LEM2_AUDIT_ARGS="--legacy-producer-commit 528afd9e --workers 2" \
  docker/phase3/remote_run_v3.sh audit_v2 "$OUT_ROOT" "$V2_RUN_DIR"; echo "exit=$?"
```

- Finished arms (188 OK, 13 TIMEOUT, 5 design caps) are loaded, never recomputed. TIMEOUTs are never retried, and no
  flag exists to retry them.
- The partial budget resumes at its first unfinished arm, and the 9 not-started budgets run.
- Evidence is persisted per budget, in `v2_audit/budget_evidence/`.
- `CHECKPOINT_AUDIT.json`:
  - `adoption.batch_deadline_closed_attempts` lists the attempt closed by the step 2 record;
  - `integrity.pass` must be true.

Exit codes:

| Exit | Meaning | Action |
|---|---|---|
| 0 | COMPATIBLE (all 32 budgets, comparison and resume test passed) | hand back (step 8) |
| 1 | NOT_COMPATIBLE (field difference, parity stop or integrity failure) | stop, hand back |
| 2 | refused (R1–R5) | stop, hand back stderr |
| 4 | circuit breaker (OOM or unattributed kill) | stop. Diagnose, then the user decides on `LEM2_DIAGNOSIS_ACK` |
| 5 | INCOMPLETE | rerun the same command (next batch) |
| 6 | BLOCKED (a budget job FAILED) | stop. Diagnosis and approval needed (step 7) |
| 75 | operator stop or batch deadline (graceful) | rerun the same command |
| 124 / 137 | batch deadline reached | the launcher wrote `BATCH_DEADLINES.jsonl`. Rerun the same command; deadline-killed attempts use no retry |

## Step 6: resource validation before 3 workers

After at least one batch with 2 workers, run this read-only check:

```
python3 - "$OUT_ROOT/v2_audit/sample_v3/scheduler" <<'PY'
import json, sys, glob, collections
d = sys.argv[1]
att = [a for f in glob.glob(d + "/jobs/*.json") for a in json.load(open(f))["attempts"]]
print("job attempt classes", collections.Counter(a.get("failure_class") or "OK/none" for a in att))
print("max job peak RSS GiB", max((a.get("peak_group_rss_gib") or 0 for a in att), default=0))
ev = [json.loads(l) for l in open(d + "/EVENTS.jsonl")]
print("guard kills / breakers", sum(e["kind"] == "MEMORY_GUARD_KILL" for e in ev), sum(e["kind"] == "BREAKER_OPEN" for e in ev))
PY
```

Raise to `--workers 3` only if **all** of these hold, and the user approves after seeing the output:
1. No `MEMORY_GUARD_KILLED`, `OOM_KILLED` or `KILLED_UNATTRIBUTED` job attempt, and no circuit breaker.
2. Max job peak RSS × 3 ≤ 50% of the contract memory budget (≤ 28 of 56 GiB), and the host had that memory free
   beside its other work.
3. No new arm TIMEOUT in the 2-worker batches, or each new one has been reviewed. Contention can push an arm near the
   3,600 s cap over it (review M6), and a finalized TIMEOUT is never retried.
4. The host has 3 cores free for the audit beside its other work.

The change is the same command with `--workers 3`. Results are identical for any worker count (tested 1 vs 3).

## Step 7: BLOCKED (exit 6): requeue needs diagnosis and explicit approval (decision D4)

1. Diagnose the failed job from `v2_audit/CHECKPOINT_AUDIT.json` (`recompute.runs[].log_tail`) and
   `sample_v3/scheduler/stdio/`. Hand the diagnosis to the user.
2. Only after the user approves, write the approval file inside `$OUT_ROOT` (mounted at `/out`):
   ```
   {"diagnosis": "<what failed and why it is fixed now>", "approved_by": "<name/role>",
    "jobs": ["AUDIT__<dataset>__seedNN__<protocol>__<ordering>__<budget>"]}
   ```
3. Run:
   ```
   LEM2_AUDIT_ARGS="--workers 2 --requeue-failed-jobs --requeue-diagnosis /out/requeue_approval_<date>.json" \
     docker/phase3/remote_run_v3.sh audit_v2 "$OUT_ROOT" "$V2_RUN_DIR"
   ```

Each listed job must be FAILED now, or the run is refused before anything is written. The approval file is copied to
`v2_audit/requeue_approvals/` and its hash is put in the ledger. Finalized arm timeouts are never re-queued.

## Step 8: hand back after every batch (copy only)

Copy these into a new dated handoff directory with a `HANDOFF_SHA256SUMS.txt`, as in step 1:
- `v2_audit/`: `CHECKPOINT_AUDIT.json`, `AUDIT_ATTEMPTS.jsonl`, `AUDIT_INTEGRITY.json`, `AUDIT_SAMPLE_MANIFEST.json`,
  `RECOMPUTE_PROGRESS.json` and `budget_evidence/`;
- `v2_audit/sample_v3/scheduler/` (`jobs/`, `EVENTS.jsonl`, `PROGRESS.json`, `SCHEDULER_SUMMARY_*.json`);
- `v2_audit/sample_v3/checkpoints/**/arms/*.attempts.json`;
- `v2_audit/stage_profile/`;
- `BATCH_DEADLINES.jsonl` and `logs/v3_audit_v2.log`.
