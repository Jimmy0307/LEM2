# V3.1 Readiness Verdict (2026-12-09)

## Verdict

| Scope | Verdict | Evidence |
|---|---|---|
| V3.1 local implementation (P1–P4) | **LOCAL_READY** | Local commits 0674ea55, db10c475, f560b4a3 and the docs commit. Full suite: 511 passed, 1 skipped (container-only OOM drill), 1 xfailed (DEFECT-V31-01 reproducer). Independent review: 0 critical; both HIGH and the actionable MEDIUM/LOW findings fixed; M2 left as decision D3. Frozen packages byte-identical. |
| V4 bitset LEM2 (P5) | **FEASIBLE: equivalent on everything tested; not adopted** | 410 unit cases; 4,008 / 4,008 shadow calls identical; 8 / 8 replace-mode checkpoints identical; per-call LEM2 speedup 3.0–25.9× on the tested sizes |
| Remote audit recovery (resume the 2026-12-08 partial audit) | **BLOCKED** | (1) The remote artifacts (COST_REVIEW.md, inventory, progress ledger, arm timings) have not been handed off. (2) V3.1 is not pushed (D1). (3) Remote re-acceptance of the V3.1 commit is needed. (4) D2 decision on DEFECT-V31-01. |
| Formal pilot | **BLOCKED** (unchanged) | Needs the remote audit to pass, the D2 fix decision, and dc2a706 / ARM64 acceptance (still pending and independent of V3.1) |

## Gates checked locally

| Gate | Result |
|---|---|
| Nothing deleted; sample frozen; R1–R5 enforced before any write | Tests: refusals (exit 2) leave reports and state unchanged |
| Finished arms never recomputed; finalized TIMEOUT never retried; interrupted attempts kept | Tests: legacy adoption, deadline SIGTERM / SIGKILL, interrupted resume |
| Sequential = parallel = interrupted-and-resumed | Identical science and evidence (`--workers 1` vs 3) |
| Statistics reported separately (completion, scientific success, parity, resource failures) | `CHECKPOINT_AUDIT.json["statistics"]` |
| No silent timeout extension | Launcher keeps `run 86400`; contract limits unchanged; arm timeout unchanged |
| Stage timing incl. timeout and kill | 3 tests; real-data overhead 1.2–2.0%; profiled checkpoints identical |
| Cost registry separates measured / estimated / censored / unknown; no extrapolation | 4 tests; COMPUTATIONAL_BUDGET_REGISTRY.md |
| Frozen `roughset/`, `fedrs/`, `harness/`, `phase3/config.py` | `git diff c4750d30 -- …` is empty |
| Compute fingerprint | Equal for d3d772db, 31e063d3, 528afd9e and V3.1 (`db0cbf67…`) |
| `main`, tags, prereg, V1 baseline, historical checkpoints | Untouched |
| Remote operation, pilot, 42 seeds, push, release tag | None performed |

## Decisions needed from the user

| ID | Decision | Notes |
|---|---|---|
| D1 | Push `research/phase3-v3.1-audit-recovery-20261209` (and optionally the V4 experiment branch) | The earlier 9abef5cc push question is also still open |
| D2 | DEFECT-V31-01 fix option A / B / C | A recommended (fix plus declared, tested path-only equivalence) |
| D3 | Review M2: should a batch-level kill consume an arm's single retry? | Retry-policy change; not changed |
| D4 | `--requeue-failed-jobs` if the remote audit reports BLOCKED | Only after diagnosis |
| D5 | Audit workers on the remote host (1 or ≤ 4) | Default 1 |
| D6 | Adopt V4 bitset LEM2 for the pilot? | Needs review, remote shadow equivalence and acceptance first |
| D7 | Handoff channel for the remote artifacts in REMOTE_HANDOFF_SPEC §1 | The classmate runs the copy and manifest commands |
