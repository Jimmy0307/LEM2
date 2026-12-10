# V3 / V3.1 / V4 Version Reconciliation (2026-12-09; hotfix rows 2026-12-11)

"Fingerprint" is the compute fingerprint from `phase3.audit_state.compute_fingerprint`: a SHA-256 over the frozen
sources, the frozen source metadata and the Phase 3 compute modules. The test
`tests/test_phase3_v31_audit_recovery.py::test_known_producers_and_this_tree_share_the_v3_compute_fingerprint`
recomputes it from git for every known producer.

| Commit | What | Branch on GitHub (before this closure) | Fingerprint |
|---|---|---|---|
| d3d772db | V3 accepted local baseline (gate 14) | ancestor of the V3 branch | db0cbf67… |
| 31e063d3 | V3 final HEAD acceptance docs | `research/phase3-v3-optimized-20261207` (tip) | db0cbf67… |
| 528afd9e | remote audit fix: contract propagation. Producer of the 12/08 partial audit | `fix/phase3-v3-remote-audit-20261207` (tip; 31e063d3 + 1) | db0cbf67… |
| 9abef5cc | local scaling-benchmark evidence (docs only, on 31e063d3) | not on GitHub | db0cbf67… |
| c4750d30 | merge of 9abef5cc onto 528afd9e (V3.1 base) | not on GitHub | db0cbf67… |
| 0674ea55 | V3.1 P1–P3: resumable audit, scheduler-based execution, stage profiler | not on GitHub | db0cbf67… |
| db10c475 | V3.1 review fixes (refusal before writes, BLOCKED + requeue) | not on GitHub | db0cbf67… |
| f560b4a3 | V3.1 computational budget registry | not on GitHub | db0cbf67… |
| 95d908a6 | V3.1 docs and evidence; launcher pass-through. **Pre-fix baseline of DEFECT-V31-01** | not on GitHub | db0cbf67… |
| a03c45b8 | **DEFECT-V31-01 fix (D2 option A), isolated**: loader path, declared equivalence | not on GitHub | **5012baf2…** |
| a12a2417 | D3 verified batch deadline, D4 requeue approval, launcher deadline record and appended logs, acceptance runs V3.1 tests | not on GitHub | 5012baf2… |
| (docs tip) | this closure: runbook, reconciliation, final registry, verdict | — | 5012baf2… |
| (hotfix code) | **DEFECT-V31-02 fix**: arm attempt closed from its own checkpoint after a kill between save and end; git acceptance image `Dockerfile.v31`; launcher preflight. Branch `hotfix/phase3-v3.1-attempt-reconcile-20261211` | not on GitHub | 5012baf2… (unchanged: bookkeeping only) |
| (hotfix docs) | `HOTFIX_20261211_ATTEMPT_RECONCILE.md`, runbook step 2/3 corrections, evidence | not on GitHub | 5012baf2… |
| 8a6816ea | V4 experiment: bitset LEM2 and shadow harness, on 0674ea55 | not on GitHub | not a producer (V4 is never called by Phase 3 runs) |

Full fingerprints:
- `db0cbf67f0f23f8ad1c4eaa2d6abd1497fc78cdc3a8d4b885eaa2a5a75645b32` (V3, V3.1 before the fix)
- `5012baf2f47ac7477de7783620cb0e79301f451b58dbd88267d6f2d1552fbde1` (V3.1 from a03c45b8)

**Compatibility.** Results produced under db0cbf67 are adopted by 5012baf2 code only through the declared equivalence
`DECLARED_EQUIVALENCES` (DEFECT-V31-01 loader cache path). It is verified three ways:
- the git diff of the compute sources between 95d908a6 and HEAD is exactly the two loader lines;
- the loader path is unchanged for every undotted frozen dataset name;
- real checkpoints: 19 datasets × 28 budgets = 532 budget checkpoints are identical before and after the fix, with
  0 field differences (`evidence/defect_fix/COMPARE_PRE_VS_POST_FIX.json`). GAMETES went from LOAD_FAILED to
  28 complete budgets.

A partial audit computed under db0cbf67 resumes under 5012baf2 and gives the same result as a fresh audit
(`test_pre_fix_producer_is_adopted_under_the_declared_equivalence`).

**9abef5cc.** It was inspected before pushing. It touches 14 files, all under
`docs/research/phase3_v3/final_acceptance/`: reports, CSV evidence, `SHA256SUMS.txt` and the profiling helper
`prof_lem2.py`. It contains no code under `phase3/`, `roughset/`, `fedrs/` or `harness/`. It has no credentials,
host names or personal data; the author field is the same account e-mail already on public commits. Its
LOCAL_READY verdict is the pre-remote-audit verdict of 12/08; the remote audit afterwards did not pass, and this
document set supersedes it.
- Decision: it is published only as an ancestor of the V3.1 branch (through the c4750d30 merge), not as a branch
  of its own.

**Never pushed or referenced:** the Codex originals 8db40d9e and 82a18486 are not ancestors of any branch above
(checked with `git merge-base --is-ancestor`). `main`, the tags `phase3-remote-v1-20261203` and
`phase3-remote-v2-20261204`, the prereg and the V1 baseline are unchanged. No release tag is created.

**dc2a706** (remote) is still not integrated, and ARM64 acceptance is still pending. Both are independent of V3.1.
