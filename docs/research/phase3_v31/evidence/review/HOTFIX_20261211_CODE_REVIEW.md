# Hotfix 2026-12-11: independent code reviews (evidence)

Two independent read-only reviews by a separate reviewer agent. Each received the code and the failure report, not
the author's conclusions. Findings are summarized faithfully; dispositions are the author's.

## Review 1: full hotfix diff (before commit bb951334)

Verdict: **APPROVE**. CRITICAL 0, HIGH 0, MEDIUM 5, LOW 6. Root cause confirmed: `run_budget` does summary → save →
end; a kill between save and end leaves a complete checkpoint and a STARTED attempt that the resume never touches.
Coverage confirmed for the scheduler reap path, the scheduler restart path and legacy adoption. Compute fingerprint
unchanged; fault injection not reachable in production.

| # | Finding | Disposition |
|---|---|---|
| M1 | Reconcile ran only for retryable/operator classes; a PROGRAM_ERROR in the window left the attempt open | Fixed: reconcile on every non-zero exit (`_classify`) |
| M2 | Reap path (`_classify`) untested | Fixed: 2 scheduler tests (`sigkill_after_save`, `fail_after_save`); both fail on the unfixed scheduler |
| M3 | Runbook header called step 2 copy-only although it may append | Fixed |
| M4 | Report referenced but missing | Fixed: `HOTFIX_20261211_ATTEMPT_RECONCILE.md` |
| M5 | Default image changed for all stages; preflight message misleading for a missing image | Fixed: separate "image not found" refusal; runbook builds the image first |
| L1 | `ended_utc` from checkpoint mtime | Fixed before push: no mtime used (see review 2 context) |
| L2 | Fault-injection marker not atomic; helper could leak processes | Fixed: O_EXCL claim; try/finally kills all groups |
| L3 | Dockerfile git pin bookworm-specific | Accepted: fails closed |
| L4 | `set -u` + empty arrays need bash ≥ 4.4 | Accepted: same pattern already required by the launcher |
| L5 | `safe.directory='*'` wider than needed | Fixed: `/work` |
| L6 | A kill at an arm boundary no longer counts as an unattributed job interruption | Accepted and documented (§3 of the hotfix report) |

## Pre-push re-check (owner's push conditions, 2026-12-11)

Before pushing, the evidence rule was tightened (attempt numbering, checkpoint `arm` and run `ident` consistency,
history prefix, single-read SHA-256 re-verified before the write) and the end time no longer comes from any mtime;
runbook step 2 no longer uses a log mtime and writes no record when no STARTED attempt remains.

## Review 2: adversarial review of the tightened `phase3/attempt_reconcile.py`

CRITICAL 0, HIGH 0, MEDIUM 3, LOW 4. No single-writer sequence found that closes a genuinely interrupted or unrelated
attempt; no legitimate close missed in the current or the 528afd9e format (`runner.py` and `armstore.py` are
byte-identical between 528afd9e and HEAD). mtime is never used.

| # | Finding | Disposition |
|---|---|---|
| M1 | A failed write (`OSError`) propagated and could abort the reap or the restart recovery | Fixed: returns "not reconciled"; test with a read-only directory |
| M2 | A non-dict element in the attempts file raised `AttributeError` | Fixed: refused; test |
| M3 | Two jobs writing the same arm concurrently cannot be told apart (the checkpoint has no job token) | Documented limit: binding needs a `runner.py` change, which is inside the frozen compute fingerprint. The scheduler never schedules two jobs on one budget stem and kills a live orphan before reconciling |
| L1 | Run identity checked only against sibling checkpoints | Accepted: a mismatched checkpoint is refused by `ArmStore.load` (`ResumeRefused`) on resume anyway |
| L2 | Evidence parquet hashes not re-verified | Accepted, not covered elsewhere: reconcile only closes bookkeeping and does not vouch for evidence files; the audit's integrity check does not re-hash them either (pre-existing, out of hotfix scope; noted as an open item) |
| L3 | Loose types (`attempt: true`, `n: 1.0`) | Accepted: unreachable from the runner |
| L4 | `atomic_json` has no fsync | Accepted: a torn checkpoint fails parsing, so it is not reconciled (safe) |
