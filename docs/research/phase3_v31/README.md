# Phase 3 V3.1: Audit Recovery & Performance Engineering

Engineering documents (local). They are not research results.

| Document | Deliverable |
|---|---|
| [V31_READINESS_VERDICT.md](V31_READINESS_VERDICT.md) | LOCAL_READY / BLOCKED verdict, gates, decisions D1–D7 |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Implementation and development log (P0–P5, review, commits) |
| [REMOTE_HANDOFF_SPEC.md](REMOTE_HANDOFF_SPEC.md) | Remote artifacts to hand back (with hashes); approved decisions D1–D7 |
| [REMOTE_RESUME_RUNBOOK.md](REMOTE_RESUME_RUNBOOK.md) | Exact remote handoff and resume steps (2 → 3 workers, deadline record, requeue approval) |
| [VERSION_RECONCILIATION.md](VERSION_RECONCILIATION.md) | Commits, branches and compute fingerprints across V3, V3.1 and V4; the 9abef5cc decision |
| [STAGE_PROFILING_REPORT.md](STAGE_PROFILING_REPORT.md) | Stage-level timing and peak memory |
| [COMPUTATIONAL_BUDGET_REGISTRY.md](COMPUTATIONAL_BUDGET_REGISTRY.md) | DATASET50 cost registry, scheduling scenarios, long-tail risk |
| [V4_FEASIBILITY_REPORT.md](V4_FEASIBILITY_REPORT.md) | Exact bitset LEM2 and intra-model parallelism |
| [DEFECT_V31_01_DOTTED_CACHE_PATH.md](DEFECT_V31_01_DOTTED_CACHE_PATH.md) and [DEFECT_V31_01.patch](DEFECT_V31_01.patch) | Defect found; fixed in a03c45b8 (option A) |

Tests:
- `tests/test_phase3_v31_audit_recovery.py`: non-destructive recovery, and sequential vs parallel vs interrupted
  parity.
- `tests/test_phase3_v31_stage_profile.py`
- `tests/test_phase3_v31_cost_registry.py`
- `tests/test_phase3_v31_defect_dotted_cache.py`
- On the experiment branch: `tests/test_v4_lem2_bitset.py`.

The design of the audit state and the compatibility rules R1–R5 is documented in the `phase3/audit_state.py` module
docstring. `evidence/` holds the CSV and JSON data behind the reports, with hashes in `SHA256SUMS`.

## Hotfix 2026-12-11

`HOTFIX_20261211_ATTEMPT_RECONCILE.md`: DEFECT-V31-02 (arm attempt vs arm checkpoint after a kill between save and
end, found by the remote acceptance run), git in the acceptance image, skipped-test analysis, runbook step 2 fix.
