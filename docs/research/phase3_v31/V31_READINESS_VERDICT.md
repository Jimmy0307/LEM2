# V3.1 Readiness Verdict: local closure (2026-12-09)

## Verdict

| Scope | Verdict | Evidence |
|---|---|---|
| V3.1 local implementation (P1–P4) and the approved D2–D5 changes | **LOCAL_READY** | Full suite at a12a2417: 520 passed, 1 skipped (container-only OOM drill), 0 xfail (11 min 48 s). Frozen packages byte-identical. Fingerprint 5012baf2, with a declared and tested equivalence to the V3 producers |
| V4 bitset LEM2 (P5) | **EXPERIMENTAL** (D6) | 410 unit cases; 4,008/4,008 shadow calls identical; 8/8 checkpoints identical. Not used by any run until integrated acceptance, ARM64 and full-size validation pass |
| Remote audit resume | **BLOCKED** (on remote and human steps only) | Needs, in order: the step 1–2 handoff of the 12/08 state and the deadline record, the user's go-ahead, then remote re-acceptance of the V3.1 tip (`REMOTE_RESUME_RUNBOOK.md`) |
| Formal pilot | **BLOCKED** (unchanged) | Needs the remote audit to pass, plus dc2a706 integration and ARM64 acceptance (independent of V3.1) |

## Gates checked locally

| Gate | Result |
|---|---|
| Nothing deleted; sample frozen; R1–R5 enforced before any write | Tests: refusals (exit 2) leave reports and state unchanged |
| Finished arms never recomputed; finalized TIMEOUT never retried; attempt histories kept | Tests: legacy adoption, deadline SIGTERM / SIGKILL, interrupted resume |
| D2: isolated fix with the pre-fix baseline kept (95d908a6 → a03c45b8) | git-verified equivalence; 532 identical checkpoints on 19 datasets; GAMETES computes; a pre-fix partial audit resumes identically |
| D3: a verified batch deadline uses no arm retry | Tests: verified vs unverified kill; ArmStore retry count; legacy operator record; verification rules (exit before the deadline or a wrong deadline is not verified) |
| D4: requeue only with a diagnosis and explicit approval | Tests: missing, incomplete or non-FAILED approval refused before writes; approval archived and hashed |
| Sequential = parallel = interrupted-and-resumed | Identical science and evidence (1 vs 3 workers) |
| No timeout extended | `run 86400`, arm 3,600 s, job 172,800 s, grace 120 s unchanged |
| Frozen `roughset/`, `fedrs/`, `harness/`, `phase3/config.py` | `git diff c4750d30 -- …` is empty |
| `main`, tags, prereg, V1 baseline, historical checkpoints | Untouched; no release tag |
| Remote operation, audit restart, pilot, 42 seeds | None performed |

## Remaining blockers

1. The 12/08 remote state has not been handed off yet (runbook step 1), and the deadline record has not been
   written (step 2).
2. The user's go-ahead, then remote re-acceptance of the V3.1 tip (step 3).
3. The audit resume itself (steps 4–5, 2 workers; 3 only after the step 6 gate).
4. dc2a706 integration and ARM64 acceptance, which are independent.
5. V4 adoption gates (D6): not started, by instruction.
