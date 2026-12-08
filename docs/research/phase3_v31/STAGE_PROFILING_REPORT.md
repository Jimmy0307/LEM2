# V3.1 Stage-Level Profiling Report (P3)

Status: **local engineering evidence only**. Benchmark samples are engineering subsamples (`ENGINEERING_BENCHMARK_ONLY`) and
are not research results. Hardware: one laptop, WSL 2 (Ubuntu, Python 3.12.3, 32 logical CPUs, ~10 GB WSL RAM), all
thread pools pinned to 1. Two benchmark lanes ran concurrently, and the cost probes ran next to them, so the absolute
times are contended local times, not remote estimates.

## 1. What is recorded

`phase3/stage_profile.py` is an opt-in runner entry module (`python -m phase3.stage_profile …`, or
`checkpoint_audit` without `--no-stage-profile`). It wraps the compute functions at run time and leaves no change on
disk. `runner.py` and the frozen packages are byte-identical, so the compute fingerprint is unchanged.

| Requested stage | Recorded as | Granularity |
|---|---|---|
| data loading and layout | `budget:data_loading`, `budget:layout` | per budget |
| discretization | `discretization` | per arm |
| local exact reduct | `local_exact_reduct` | per arm |
| global exact reduct | `global_exact_reduct` | per arm |
| greedy reduct | `greedy_reduct` | per arm |
| LEM2 induction | `lem2_induction` | per arm |
| rule-context construction | `rule_context` | per arm |
| rule matching | `rule_matching` | per arm |
| conflict-policy resolution | `conflict_resolution` | per arm |
| rule-table generation | `rule_table` | per arm |
| checkpoint persistence | `checkpoint_persistence`, `budget:checkpoint_persistence` | per arm and per budget |
| (other) | `scoring`, `arm_other`, `budget:other` | residual self time |

Each record holds wall time, CPU time and self time (time minus nested stages), plus RSS at start and end and the peak
RSS sampled every 0.05 s. Records go to `OUT/stage_profile/<host>_<pid>.jsonl`, never into checkpoints.
- **Timed-out or interrupted stages.** The end record carries the exception name as its status, for example
  `_Timeout` (the frozen per-arm SIGALRM), `OperatorInterrupt` (SIGTERM) or `MemoryError`, together with the time
  spent.
- **SIGKILL.** A heartbeat every 30 s leaves an open stage with an elapsed lower bound. `stage_report` lists these in
  `OPEN_STAGES.csv`.

Aggregation: `python -m phase3.stage_report DIRS --out DEST` writes `STAGE_PROFILE_BY_ARM.csv`, `STAGE_SUMMARY.csv` and
`OPEN_STAGES.csv`.

## 2. Tests (`tests/test_phase3_v31_stage_profile.py`, 3 passed)

1. The profiled and plain runners give identical checkpoints (openml_1480, all 4 orderings, evidence `all`). All 12
   requested stages are present. For every arm, the self times sum to the arm wall time within 1%. No profile file
   enters the run directory.
2. A LEM2 stage stopped by the arm timeout is recorded with status `_Timeout` and its elapsed time.
3. After SIGKILL in the middle of LEM2, the heartbeat leaves open `lem2_induction`, `arm_total` and `budget_total`
   stages with a lower bound ≥ the heartbeat interval.

## 3. Overhead and parity on real data

| Pair (SOURCE, 60_20_20, 9 arms) | plain wall s | profiled wall s | overhead | peak RSS MB plain / profiled | checkpoint comparison |
|---|---|---|---|---|---|
| covertype n=10,000, F12 | 31.45 | 32.07 | +2.0% | 208.1 / 209.3 | 238 fields, 0 differences, 9/9 arms OK in both |
| covertype n=50,000, F12 | 170.80 | 172.81 | +1.2% | 378.1 / 378.5 | 238 fields, 0 differences, 9/9 arms OK in both |

Caveat: `cpu_s` also counts the RSS sampler thread. In the 300 s timeout run, CPU was 313.6 s against 300.0 s wall,
about 4.5%. Wall time and self-wall shares are unaffected.

## 4. Stage self time (seconds; one budget, all 9 SOURCE arms unless noted)

| Run | rows | k | budget wall s | peak RSS MB | discretization | local exact | global exact | greedy | **LEM2** | rule ctx | matching | conflict | rule table | persist |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cov10k F12 | 10,000 | 12 | 32.1 | 209 | 0.1 | 0.0 | 0.0 | 0.8 | **23.1** | 1.6 | 0.9 | 0.3 | 2.2 | 0.0 |
| cov10k F16 | 10,000 | 16 | 58.8 | 213 | 0.1 | 0.0 | 0.0 | 1.5 | **49.8** | 1.8 | 1.1 | 0.3 | 2.5 | 0.0 |
| cov50k F12 | 50,000 | 12 | 172.8 | 379 | 0.1 | 0.1 | 0.1 | 5.2 | **132.9** | 9.6 | 6.0 | 1.7 | 13.8 | 0.0 |
| cov100k F12 | 100,000 | 12 | 337.9 | 480 | 0.3 | 0.2 | 0.2 | 12.7 | **256.6** | 18.8 | 12.8 | 3.9 | 27.2 | 0.0 |
| covertype full F6 | 581,012 | 6 | 144.0 | 1,965 | 0.4 | 0.5 | 0.8 | 17.0 | **64.7** | 11.0 | 9.2 | 4.0 | 15.8 | 0.0 |
| higgs10k F12 | 10,000 | 12 | 170.4 | 238 | 0.0 | 0.0 | 0.0 | 0.9 | **144.1** | 7.3 | 4.5 | 1.3 | 10.5 | 0.1 |
| higgs10k F16 | 10,000 | 16 | 473.9 | 269 | 0.1 | 0.1 | 0.0 | 1.8 | **432.8** | 11.1 | 7.1 | 2.1 | 17.0 | 0.1 |
| Higgs full F6 | 1,000,000 | 6 | 148.8 | 1,977 | 0.8 | 0.9 | 1.4 | 32.7 | **55.0** | 9.3 | 8.4 | 4.4 | 12.4 | 0.0 |
| higgs50k F16, C1 only, arm timeout 300 s | 50,000 | 16 | 301.3 | 306 | 0.1 | 0.0 | – | – | **299.9 (`_Timeout`)** | – | – | – | – | 0.0 |

Share of arm wall time:
- **LEM2** is the largest stage everywhere:
  - 76.5–78.3% on covertype at F12;
  - 86.4% on covertype at F16;
  - 85.3% and 91.6% on Higgs at F12 and F16;
  - 39.9% and 47.5% at F6 on the two full-size datasets, where greedy reduct takes 23.7% and 12.5%.
- **Exact reducts** (local and global) take ≤ 2%. This follows from the frozen design cap: exact arms run only for
  k ≤ MAX_EXACT_FEATURES.
- **Prediction side** (rule context, matching, conflict resolution, rule table) takes 10–20% at k ≤ 12 and less at
  k = 16.
- **Small datasets** (19 datasets of the cost probe, one task each, 89.7 s of arm self time): LEM2 39%, per-arm
  residual (`arm_other`) 22%, greedy reduct 8%, local exact reduct 7%, rule table 5%. Data loading took 0.07 s in
  total.
- **Peak RSS** per budget process stayed ≤ 2.0 GB at full size (581k and 1M rows, F6). That is well inside the
  contract's L-tier reservation of 8 GiB.

Interpretation, limited to these measurements: on the large or wide budgets that set the pilot's long tail, the arm
time is LEM2 time. LEM2 time grows faster than linearly in k: Higgs 10k goes from 144 s to 433 s between F12 and F16.
It also grows with rows, at roughly the row ratio for covertype from 10k to 100k at F12. This motivated P5 (exact
bitset LEM2). Nothing here is extrapolated to sizes that were not run.

## 5. Evidence files

`evidence/stage/`:
- per-run `STAGE_SUMMARY.csv`, `STAGE_PROFILE_BY_ARM.csv` and `OPEN_STAGES.csv` (empty: no open stages);
- `STAGE_BENCH_RESULTS.jsonl` (outcome, wall, peak RSS and caps per item);
- `stage_plan.json`;
- the small-dataset summary `probe_STAGE_SUMMARY.csv`.

Hashes are in `SHA256SUMS`.
