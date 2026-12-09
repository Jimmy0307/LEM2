# V3.1 Computational Budget Registry: frozen DATASET50, pilot stage (P4)

Status: **engineering planning, not research results.** It is built by `python -m phase3.cost_registry` (command in §6).
Final build: after the DEFECT-V31-01 fix (a03c45b8), GAMETES was measured with the fixed loader and is now MEASURED.
The pre-fix build is kept in `evidence/registry_prefix/`.
The data are in `evidence/registry/`:
- `COMPUTATIONAL_BUDGET_REGISTRY.csv`: per dataset;
- `COST_BY_ARM_UNIT.csv`: per (dataset, ordering, budget, arm) unit of one task;
- `SCHEDULING_SCENARIOS.csv`;
- `ARM_OBSERVATIONS.csv`: every observation used, with its source label.

## 1. Rules

The unit is one arm of one budget of one task: (dataset, ordering, budget, arm).
The pilot (contract `stages.pilot`) has 10 seeds × 3 protocols = 30 tasks per dataset, 1,500 tasks in all.

| Class | Meaning | low / point / high (s) |
|---|---|---|
| MEASURED | The unit ran on the full dataset and finished (OK or a recorded design cap) | min / median / max of the observations; high is capped at the remote arm timeout |
| RIGHT_CENSORED | The unit was stopped by a timeout or wall cap | the cap reached / none / remote arm timeout (3,600 s) |
| ESTIMATED | Not run, but the same (budget, arm) was measured on the same full dataset under another ordering (same k, different feature subset) | min / median / max of those runs |
| DESIGN_CAP | Exact reduct over k > MAX_EXACT_FEATURES; never attempted by design | 0 / 0 / 0 |
| UNKNOWN | No full-data evidence | 0 / none / 3,600 (the frozen remote arm timeout, which the contract enforces) |

Additional rules:
- **No cross-dataset extrapolation, and no row scaling.** Subsample measurements (scaling benchmark, stage bench) are
  listed only as context, in the `subsample_observations` and `benchmark_censors` columns.
- **V2 times are kept separate.** They come from a different implementation and appear only in the
  `v2_*_context` columns.
- **Hardware.** Every local time was measured on the local laptop under contention (see
  STAGE_PROFILING_REPORT §0). It is not a remote time.
- **Pilot totals use one measured task per dataset.** MEASURED units were measured in 1 to 3 local tasks:
  - seed 1 / 60_20_20;
  - for 19 datasets also seed 2 / 80_20 and 64_16_20;
  - for the full-size benchmark rows, seed 1 / 60_20_20 only.

  Pilot totals multiply the per-task numbers by 30. Applying them to the other seeds and protocols is a
  within-dataset estimate, and the min–max spread is carried in low and high.
- `full_features` comes from the verified FETCH cache where available (22 datasets). Otherwise it comes from the
  manifest's `original_features`, an upper bound labelled `MANIFEST_ORIGINAL_FEATURES`, because the PHASE3_FULL_V1
  rule may drop features.

## 2. Evidence used

| Source label | What | Units |
|---|---|---|
| LOCAL_V3_PROBE | V3 runner, full data, 20 small datasets (≤ 2,000 rows, ≤ 24 features; local smoke guard). Seed 1 / 60_20_20 for all; seed 2 / 80_20 and 64_16_20 for 19. GAMETES: seed 1 / 60_20_20 after the DEFECT-V31-01 fix (it failed to load before) | all units of these datasets |
| LOCAL_V3_BENCH | V3 scaling benchmark (`v3_final/bench`), SOURCE ordering. Full-row permutations of covertype (581,012 rows) and Higgs (1,000,000 rows) at F6, F12 and F16, arm timeout 600 s, wall cap 1,800 s | some covertype / Higgs units; censored ones |
| LOCAL_V3_STAGEBENCH | stage bench (this report set); full-row covertype F6 and Higgs F6 | same |
| LOCAL_V2_BENCH | V2 scaling benchmark | context only |
| Subsamples (n = 1k to 100k) | scaling benchmark and stage bench | context only |
| **missing** | the remote V3 audit (`sample_v3`: 206 arm checkpoints, 23.71 h) and the remote V2 pilot | waiting for the handoff (REMOTE_HANDOFF_SPEC §1) |

## 3. Results per dataset (one task)

Datasets by evidence class:
- **MEASURED: 20.** All 20 small probe datasets.
  - Measured task time 0.8–20.1 s (point), and 93.3 s for GAMETES (1,600 rows, 20 features).
  - Peak RSS ≤ 170 MB.
  - All S tier.
- **RIGHT_CENSORED: 2.**
  - **covertype (L tier):** 16 measured, 30 estimated, 2 censored and 120 unknown units per task. Task lower bound
    7,319 s. Peak RSS 2.1 GB.
  - **Higgs, openml_42769 (L tier):** 9 measured, 17 estimated, 2 censored and 140 unknown units per task. Task
    lower bound 1,622 s. Peak RSS 2.2 GB.
  - Censored units: on covertype full F16, C0 and C1 (exact) hit `TIMEOUT>600s` locally. The Higgs full F12 budget
    hit the 1,800 s wall cap.
- **UNKNOWN: 28.** Every dataset above 2,000 rows except the two benchmark datasets.

Arm units per task over all 50 datasets: 7,150, split as follows.

| Class | Units |
|---|---|
| MEASURED | 2,205 |
| ESTIMATED | 47 |
| RIGHT_CENSORED | 4 |
| DESIGN_CAP | 364 |
| UNKNOWN | 4,530 |

## 4. Scheduling scenarios (pilot, 1,500 tasks)

Jobs are grouped exactly as `phase3.scheduler.build_jobs` does it:
- the job unit follows the FULL-width tier: S = task, M = ordering, L/XL = budget;
- tier and reservation are set per job width;
- the replay follows the admission loop: workers ≤ N, summed reservations ≤ 56 GiB, at most 4 L and 2 XL jobs at
  once.

Totals: 3,570 jobs (S 1,290, M 600, L 1,680). Durations are the scenario bounds, not forecasts.

| Workers | Order | Scenario | Total core-h | Makespan h | Longest job h | Jobs that could exceed the 48 h job timeout |
|---|---|---|---|---|---|---|
| 4 | light_first | LOWER BOUND | 75.9 | 19.0 | 0.48 | 0 |
| 8 | light_first | LOWER BOUND | 75.9 | 18.8 | 0.48 | 0 |
| 16 | light_first | LOWER BOUND | 75.9 | 18.8 | 0.48 | 0 |
| 16 | cost_desc | LOWER BOUND | 75.9 | 18.6 | 0.48 | 0 |
| 16 | light_first | POINT WHERE KNOWN | 136,076 | 9,991 | 168 | 990 |
| 16 | cost_desc | CEILING | 136,076 | 8,917 | 168 | 990 |

Lower bound by tier: L 74.5 core-h, M 0.0, S 1.4.

## 5. What this means: uncertainty and long-tail risk

1. **The two L-tier datasets set a minimum makespan of about 18.6–19.0 h for the pilot, whatever the number of
   workers.**
   - Their lower-bound work is 74.5 core-hours, and the contract runs at most 4 L jobs at a time. 4 vs 16 workers
     does not change this bound.
   - The bound is itself a lower bound. It counts censored units at the local cap reached (600 s), unknown units at 0,
     and uses local hardware.
2. **Uncertainty is dominated by UNKNOWN units, not by the measured ones.**
   - The gap between 76 and 136,000 core-hours is mostly the 3,600 s arm cap applied to 4,530 unknown units per task.
   - The ceiling only says the contract caps make the pilot finite. It is not an expectation.
3. **Wide, unmeasured datasets bundled into large jobs are a long-tail risk against the 48 h job timeout.**
   - The contract job unit follows the FULL-width tier.
     - **S tier, one job per task** (all 4 orderings × all budgets, up to 168 arm units): openml_1468 (856 features),
       openml_41144 (259) and openml_1501 (256).
     - **M tier, one job per ordering** (all budgets, up to 42 arm units): openml_4134 (1,776), openml_40978 (1,558)
       and openml_1486 (118).
   - Their FULL-width budgets run greedy reduct and LEM2 over hundreds of attributes. Exact arms are design-capped.
   - A JOB_TIMEOUT is retried once and then FAILED.
   - Under the ceiling, 990 jobs could exceed 48 h. That figure covers every unmeasured S or M dataset, because an
     unknown unit is set to the 3,600 s cap, so it marks where evidence is missing, not a prediction.
   - The six wide datasets are the ones where the job bundling makes a real timeout plausible.
   - None of them has a local measurement. The remote V2 pilot times or the audit sample are the first evidence to
     look at.
4. **Do not use small-data speedups for the large datasets.** The V3/V2 speedups measured on subsamples, and the V4
   bitset results, are not applied to any unmeasured dataset.
5. **Evidence that would shrink the interval most, in order:**
   - (a) the remote audit `sample_v3` arm times, by handoff;
   - (b) the remote V2 pilot per-arm times, as context;
   - (c) a measured remote acceptance run of one task on each high-dimensional dataset.

## 6. Reproduce

```
python -m phase3.cost_registry OUT --manifest docs/research/phase3_20261203/DATASET50_MANIFEST.csv \
  --contract phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json \
  --run LOCAL_V3_PROBE=<probe run dir> ... \
  --bench-manifest <bench>/BENCH_SAMPLE_MANIFEST.csv --bench-results <bench>/e2e_results.jsonl \
  --bench-run LOCAL_V3_BENCH=<bench>/e2e/v3 --bench-run LOCAL_V2_BENCH=<bench>/e2e/v2 \
  --bench-run LOCAL_V3_STAGEBENCH=<stage bench run> ... \
  --prepared-cache <probe cache> --prepared-cache <bench cache>
```

Tests: `tests/test_phase3_v31_cost_registry.py`, 4 tests:
- the evidence classes stay separate, and subsample and V2 observations never count;
- units follow the frozen controls and the design cap;
- the replay respects tier caps and the memory budget;
- the job grouping equals `scheduler.build_jobs`.
