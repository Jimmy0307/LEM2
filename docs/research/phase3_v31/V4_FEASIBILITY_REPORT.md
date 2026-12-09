# V4 Feasibility Report: exact bitset LEM2 and intra-model parallelism (P5)

Status: **experiment, local engineering evidence only.**
- Branch `experiment/v4-lem2-bitset-20261209` (commit 8a6816ea, worktree `/home/user/lem2_v4exp`), separate from
  V3.1. It is not used by any Phase 3 run, and nothing is pushed.
- The frozen `roughset/` is not modified. The bitset LEM2 is a new module that the frozen code never calls.
- Adopting it in a pilot would be a compute change. That needs a decision and remote acceptance (§5).

Why: stage profiling (STAGE_PROFILING_REPORT §4) showed LEM2 induction at 76–92% of arm wall time on the
long-tail budgets (k ≥ 12), and at 40–48% at k = 6 on the full-size datasets.

## 1. Design: `v4/lem2_bitset.py`

It is a step-for-step transcription of the frozen `roughset.core.induce_lem2` (V6.1). Only the set representation
changes: each object set is a Python `int` bitmap, with bit i = row i after `reset_index`.
- Intersection is `&`.
- Subset is `x & ~B == 0`.
- Cardinality is `int.bit_count()`.

Everything that can influence the output is kept identical:

| Element | Kept identical |
|---|---|
| Block dictionary | Same insertion order: columns in order, values in `pd.unique` order. Same pandas `==` equality, so a NaN value gets an empty block. Same key collisions. |
| Concepts | Visited in `pd.unique(decision)` order. Lower approximations come from the frozen `lower_approximation` function itself. |
| `choose_best_pair` | Same candidate scan and `pair in T` membership test. Same stable `list.sort` on (-overlap, \|block\|, str(pair)) and the same RuntimeError. |
| `minimize_complex`, `remove_redundant_complexes` | Same loops, removal order and early `break`. |
| Complex block | Kept as a running AND while T grows (AND is associative). The frozen code recomputes the same intersection from U at every step. |
| Empty reduct | Handled as in the frozen `induce_lem2_on_reduct`. |

## 2. Equivalence evidence (no claim beyond this)

| Test | Scope | Result |
|---|---|---|
| `tests/test_v4_lem2_bitset.py` | 405 random-frame cases × 4 repetitions: n ∈ {1, 2, 7, 40, 160}, 1–4 attributes, 2–6 values, 1–3 classes, NaN at 15%, mixed int/str values, shuffled non-default indexes. Also: empty reduct (3), numeric and float columns, categorical dtype. Wherever the frozen code raises (RuntimeError, or pandas `ValueError` on NaN groupby keys), the bitset code must raise the same type and message. | **410 passed** |
| Shadow mode: 19 small DATASET50 datasets, one task each (seed 1, 60_20_20, all 4 orderings, all arms) | Every LEM2 call of the real pipeline runs both implementations on the same input. The run returns the frozen rules. | **3,872 / 3,872 calls with identical rule lists** |
| Shadow mode: covertype and Higgs engineering samples (10k, 50k, 100k rows at F12/F16; full 581k and 1M rows at F6), SOURCE, all 9 arms | same | **136 / 136 calls identical** (≤ 600,000 training rows, ≤ 16 attributes) |
| Replace mode: the same 8 budgets, bitset rules used | Whole checkpoints compared with the V3 reference runs (`compare_v2_v3`) | **8 / 8 budgets identical**: 238 fields each, 0 differences, 9/9 arms OK in both, no success-set change |

What has **not** been tested, so no claim is made:
- training sets above 600,000 rows or above 16 LEM2 attributes;
- FULL-width budgets of the wide datasets (hundreds of attributes);
- the frozen `fedrs` β-LEM2 variant;
- remote hardware;
- any dataset outside the tested set.

## 3. Speed (local laptop, 2 benchmark lanes concurrently)

Per-call ratios are paired: frozen time / bitset time on the identical input in the same process, from shadow mode.
They are robust to load. Ratios are only computed for calls where the frozen time exceeds 10 ms.

| Budget (all 9 arms) | LEM2 calls | Frozen LEM2 s | Bitset LEM2 s | Sum ratio | Per-call median (min–max) |
|---|---|---|---|---|---|
| covertype 10k F12 | 17 | 22.4 | 2.0 | 11.0× | 7.8× (6.1–16.3) |
| covertype 10k F16 | 17 | 48.2 | 3.1 | 15.8× | 10.6× (7.9–24.4) |
| covertype 50k F12 | 17 | 130.7 | 5.9 | 22.2× | 19.1× (14.1–29.2) |
| covertype 100k F12 | 17 | 239.6 | 9.3 | 25.7× | 25.9× (22.3–27.1) |
| covertype full (581k) F6 | 17 | 57.6 | 15.3 | 3.8× | 3.7× (3.3–4.0) |
| Higgs 10k F12 | 17 | 138.6 | 11.9 | 11.7× | 11.7× (9.5–13.3) |
| Higgs 10k F16 | 17 | 410.9 | 37.6 | 10.9× | 13.1× (10.2–16.1) |
| Higgs full (1M) F6 | 17 | 53.9 | 11.8 | 4.6× | 3.0× (2.5–6.0) |
| 19 small datasets | 3,872 | 31.6 | 22.9 | 1.4× | about 1.0–1.7× per dataset; single calls 0.4–6.8× |

End to end, one budget with replace mode against the V3 reference run. These are different runs under different
contention, so the figures are indicative:

| Budget | V3 wall s | V4 wall s | Ratio | Peak RSS MB V3 → V4 |
|---|---|---|---|---|
| covertype 10k F12 | 31.5 | 9.6 | 3.3× | 208 → 205 |
| covertype 10k F16 | 58.8 | 11.6 | 5.1× | 213 → 208 |
| covertype 50k F12 | 170.8 | 44.0 | 3.9× | 378 → 351 |
| covertype 100k F12 | 337.9 | 89.0 | 3.8× | 480 → 476 |
| covertype full F6 | 144.0 | 93.0 | 1.5× | 1,965 → 2,201 (+12%) |
| Higgs 10k F12 | 170.4 | 36.8 | 4.6× | 238 → 239 |
| Higgs 10k F16 | 473.9 | 76.5 | 6.2× | 269 → 273 |
| Higgs full F6 | 148.8 | 121.2 | 1.2× | 1,977 → 1,992 |

Observations, limited to these runs:
1. **The gain grows with rows and with k.** The frozen set operations are O(rows) Python-object work. The bitset
   operations are word-parallel C loops.
2. **The gain is small at full size and F6.** LEM2 is only 40–48% of the arm there (Amdahl). Each LEM2 call is
   already cheap, and the remaining time is greedy reduct and the prediction side.
3. **On small datasets the gain is about 1–2×,** and single tiny calls can be slower because of the bitmap-building
   overhead.
4. **Memory.** Bitmaps cost about rows/8 bytes per block. Peak RSS was unchanged except covertype full F6 (+236 MB,
   +12%), which is still far below the L-tier reservation of 8 GiB.
5. **New bottleneck.** After V4, the next stages are greedy reduct, rule-table generation and rule-context
   construction (STAGE_PROFILING_REPORT §4). V4 does not change them.

These ratios must not be applied to unmeasured datasets, larger row counts or larger k. The cost registry does not use
them.

## 4. Intra-model parallelism: assessment only (not implemented, not tested)

| Candidate | Determinism | Assessment |
|---|---|---|
| LEM2 per decision concept (independent coverings; rules concatenated in `pd.unique(decision)` order) | Deterministic merge by concept order | Python needs processes (GIL), and frames would be shipped or shared. After V4, the LEM2 calls measured here average 0.1–2.2 s each, so per-call process overhead would eat most of the gain. Worth considering only for the L-tier critical path |
| Arms of one budget in parallel | Arms are independent; checkpoints per arm already exist | Changes the resource model: one job would use more than one core, while the contract tiers assume one core per job. The L-tier cap (4 jobs) leaves cores idle, so this would shorten the L critical path that bounds the pilot's makespan (≥ 18.6 h lower bound). It needs contract and scheduler changes plus parity and resume tests |
| Greedy reduct candidate scoring | Order-sensitive tie-breaks need an ordered reduce | Becomes the largest remaining stage at full size. Not profiled at a finer grain |

Recommendation: no intra-model parallelism before the remote evidence (audit handoff and remote V2 pilot times) shows
where the critical path actually is on remote hardware.

## 5. Status: experimental (decision D6, 2026-12-09)

V4 stays experimental on `experiment/v4-lem2-bitset-20261209`, which is pushed as its own branch. No Phase 3 run
uses it. It may be considered for the pilot only after **all** of the following pass:
1. integrated acceptance: V4 wired into the V3.1 runner on its own branch, passing the full acceptance stage and
   shadow-mode equivalence over the acceptance manifest;
2. ARM64 verification;
3. full-size performance validation on the remote hardware, including FULL-width budgets of the wide datasets.

No V5 or further optimization work is started.

### What adopting V4 would require (not done)

1. A decision on whether to use bitset LEM2 in the pilot. It would change the compute fingerprint. Because the rules
   are identical, prior V3 results stay comparable, but R3 adoption would need a declared and tested equivalence, as
   for DEFECT-V31-01 option A.
2. An independent code review of `v4/lem2_bitset.py`. This report rests on tests; the module has had no review yet.
3. Shadow-mode equivalence on the remote hardware over the acceptance manifest, followed by remote acceptance.
4. Equivalence tests on the untested regions listed in §2, especially FULL-width wide datasets.

## 6. Evidence

`evidence/v4/`:
- `V4_BENCH_RESULTS.jsonl` (per item: outcome, wall, peak RSS, caps);
- `V4_ANALYSIS.json` (per-item call counts, matches, times, checkpoint comparisons);
- `v4_plan.json`.

Per-call records are in `/home/user/lem2_backend_runs/v31/v4/calls/*.jsonl` (local).
