# Phase 3 Preregistration — Feature Scaling and Centralized vs Federated IID

Version `phase3-feature-iid-v2-20261204` (supersedes v1 `phase3-feature-iid-v1-20261203`, params
`4b0449eb…`, before any formal run; the only change is Amendment A4 in §10). Frozen on 2026-12-04, before any
formal (remote) run. The machine-readable copy of every value below is `phase3/config.py`. Its SHA-256 over the
parameter set is `params_sha256 = a55bfdfb58914525ddaa530af28f16009111c4ade69e82df8b02b711d363157c`. The runner writes it into
every checkpoint and refuses to resume a directory frozen with another value. Changing any parameter requires a
new preregistration version. Local runs before this freeze were smoke tests only, on 6 small datasets (listed in
§9); they are not used for any formal estimate.

What this round does not do:
- It does not change any mathematical definition: LEM2, the reduct, discretization, the six policies, the two
  variants and the default class are the frozen V1 code.
- It does not start any DRSA algorithm enhancement.
- 鎮遠 Missing Data, the DRSA real-data criteria and Federated DRSA aggregation still wait for the professor.

## 1. Questions

| # | Question | Primary evidence |
|---|----------|------------------|
| Q1 | Why can Centralized beat Federated IID? | C1 vs F2 paired row transitions; gap decomposition; C0/F0/F1 controls |
| Q2 | Why is IID better on some datasets? | Same, by dataset; association with dataset covariates |
| Q3 | Does feature count change Conflict, Coverage and Accuracy? | Budget ladder F2…FULL at fixed rows, splits and allocation |
| Q4 | Do feature relevance, class separability and global/local reducts explain Q1–Q3? | MI ordering vs RANDOM vs NOISE; C1 vs F1 vs F2; associations |
| Q5 | Does feature scaling change which of the six conflict methods is chosen? | Validation-selected policy by budget; policy spread by budget |

## 2. Datasets

- **Formal sample.** `DATASET50_MANIFEST.csv`: 50 of the 186 Protocol-Scope datasets.
  - Selection seed 20261203, by original feature count: B1 2–6 (10), B2 7–12 (10), B3 13–24 (15), B4 25+ (15).
  - Within each bin, cells are size group × class group, with largest-remainder allocation.
  - Family cap: 2 per family. Licence is recorded only.
  - The rules R1–R9 and the script are in `select_dataset50.py`.
  - No accuracy or Centralized/IID outcome was read for the selection. All four bins reached quota.
  - The 14 family-cap skips are logged in `DATASET50_SELECTION_LOG.csv`.
- **Replacement.** Only by rule R8: the next reserve of the same bin and cell, from `DATASET50_RESERVE.csv`. A
  replacement is triggered only by a raw SHA mismatch or an unavailable source, never by results.
- **Diagnostic subset.** `DIAGNOSTIC_EXTREME_SUBSET.csv`: the 5 largest IID and 5 largest Centralized historical
  advantages. It is analysed separately and is never pooled into DATASET50 statistics.
- **Permanently excluded.** `OML51:openml_1169` and `OML51:openml_42732` are not part of this round. A future
  remote run needs its own Remote Experiment Contract.

## 3. Data, features, budgets

- **Full-feature loader.** `phase3/loader.py` implements rule PHASE3_FULL_V1; the frozen loaders are imported
  read-only.
  - Usable predictors are taken in source order, with the frozen identifier and ignore rules.
  - Feature types use the frozen per-cohort type rule.
  - The raw download must reproduce the frozen `raw_sha256`; otherwise SOURCE_MISMATCH stops that dataset.
- **One fixed row cohort per dataset, shared by every budget.**
  - Drop rows with a missing target or a missing value in any continuous predictor of the full set.
  - Map categorical missing values to the cohort's missing token.
  - Drop classes with fewer than 10 rows.
  - `__row_id__` is the position in the fixed cohort.
- **Splits and allocation are budget-invariant by construction**, verified by hashes in every checkpoint. The
  frozen SplitManager and IID partition depend only on the rows and the target.
  - 80/20: dev64 + val16 concatenated, the #4 HOLDOUT row order.
  - 60/20/20: outer seed, inner 75/25 with seed 1000+seed.
  - 64/16/20: the frozen nested split. It is used for checks and sensitivity, and supplies the validation for 80/20.
  - All three protocols share the same outer test row IDs.
- **F6 vs frozen check.** The frozen feature list on the fixed cohort is compared row by row with the frozen
  prepared frame, which is rebuilt by the frozen loader and must reproduce `prepared_sha256`.
  - Possible results: EQUIVALENT_SEQUENCE, COHORT_DIFFERENCE or VALUE_DIFFERENCE.
  - Only EQUIVALENT_SEQUENCE may claim V1 equivalence.
  - Per-dataset results are in `FEATURE_BUDGET_REGISTRY.csv`, produced by the remote FETCH stage.
- **Budgets.** F2, F4, F6, F8, F12, F16 and FULL.
  - If k is at least the full feature count, the budget is NOT_APPLICABLE: k = n would duplicate FULL; k > n has
    too few features.
  - Feature sets are never duplicated or padded.
- **Orderings.**
  - SOURCE: source order.
  - MI_TRAIN: descending plug-in mutual information on the protocol's training rows only, after the frozen
    EQUAL_WIDTH_3 fitted on those rows. Ties keep source order. Validation and test labels are never read.
  - RANDOM: `default_rng([20261203, seed, 1])`.
  - NOISE: the first k − m SOURCE features plus m label-free 3-level noise columns, with
    m = max(1, ⌊0.25k + 0.5⌋), drawn from `default_rng([20261203, seed, 2])` indexed by `__row_id__`.

## 4. Controls (same rows, discretization, default class and rule semantics)

| Arm | Clients | Reduct | Meaning |
|-----|---------|--------|---------|
| C0 | central | none (all budget features) | Centralized without reduct |
| C1 | central | exact minimum (frozen `select_minimum_reduct`) | = V1 CENTRALIZED |
| F0 | 3 IID | none | IID local induction without reduct |
| F1 | 3 IID | shared global exact reduct, computed on the pooled training rows (mechanism control, needs central access) | |
| F2 | 3 IID | local exact reducts | = V1 FED_IID |
| F3 | 3 IID partition, recombined in the central training order | exact | must equal C1 exactly |
| F4 | one client holding all training rows (federated path) | exact | must equal C1 exactly |
| C1G / F2G | central / 3 IID | `greedy_pos` (labelled GREEDY, not a minimum proof) | separate arms |

- **Arms by ordering.** SOURCE and MI_TRAIN run all nine arms. RANDOM and NOISE run C1, F2, C1G and F2G.
- **Exact parity gate.** F3 == C1 and F4 == C1 on every model must hold for the ordered rule list, default class,
  discretization, all aggregate rows and every per-row prediction for every variant and policy. A failure stops
  that dataset line (PARITY_STOP), with no retry.
- **Exact reduct resource rule.** The exact reduct is attempted only for 16 or fewer condition attributes, with a
  per-arm timeout (local 600 s, remote 3600 s). Otherwise the arm is RESOURCE_BLOCKED and recorded. It is never
  silently replaced by greedy or sampling.

## 5. Protocol, metrics, policies

- **Protocols.**
  - Main: 80/20 and 60/20/20. Sensitivity and existing-result checks: 64/16/20.
  - Seeds: a 10-seed pilot (1–10), then the existing 42 seeds after pilot acceptance, review and resource
    permission.
- **Policies and variants.** Six policies × A_ALL_RULES and B2_TRUE_AS_FALLBACK.
  - Primary: fixed STANDARD_VOTING, A_ALL_RULES, test accuracy.
  - Sensitivity: balanced accuracy and macro-F1.
  - Also reported: the validation-selected policy, by argmax of validation accuracy with frozen tie order
    SV > GS > STV > FM > PS > PG. For 80/20 the selection uses the 64/16/20 validation of the same seed.
- **Row-level evidence per model.**
  - Hashes: dataset, split row IDs, train order and client allocation.
  - Discretization cuts; global and local positive regions; all reducts.
  - Ordered rules, with provenance, global and local support and precision.
  - Per test and validation row: candidate decisions, default class, truth, per-policy predictions, state
    (SINGLE / CONFLICT / NO_RULE) and truth-in-candidates.
  - Evidence mode (Amendment A4): per-row evidence is written only in the remote acceptance stage (3 small
    datasets). Pilot and 42-seed stages write none; every aggregate row carries per-state counts instead (§10, A4).
- No dataset or arm is kept or dropped on test performance.

## 6. Analysis (dataset = unit; seeds = repeated measures)

1. **Seed averaging.** Per dataset, average over seeds first. Then report the dataset-level mean, t 95% CI,
   Win/Tie/Loss (|gap| ≤ 1e-9) and Wilcoxon signed-rank on non-zero gaps.
2. **Accuracy gap decomposition (exact, additive).**
   gap = Σ_s [#(A correct ∧ A state s) − #(B correct ∧ B state s)] / n, for s ∈ {SINGLE, CONFLICT, NO_RULE}.
   The 3×3 joint state table is also reported; the code asserts that it sums to the gap. Transitions: A-only
   correct, B-only correct, both correct, both incorrect.
3. **Candidate recall** is reported three ways: overall, covered only, and conflict rows only.
4. **Rule quality.** Global (pooled-train) vs local (producer) precision; share of rules with global precision < 1.
5. **Feature-scaling comparisons** only within the same dataset, seed, row IDs and client allocation.
6. **Associations.** The gap and the mechanism metrics are compared with feature count, MI relevance, class
   separability, singleton ratio, imbalance, sample size, cardinality and reduct size.
   - Methods: Spearman with a 2000-draw dataset bootstrap, and multivariable OLS on rank-standardized covariates
     with HC3 errors.
   - These are associations only and are never reported as causal.
7. **Multiplicity.** Q1–Q5 are reported with CIs. No single p-value is a decision rule.

## 7. Execution

- **Remote only for formal runs.** Contract: `phase3/remote/REMOTE_EXPERIMENT_CONTRACT.json`. Launcher:
  `docker/phase3/remote_run.sh`.
- **Stage order.** build → fetch (the only networked stage) → acceptance → pilot → assemble → package.
- **Acceptance gates formal compute.** The steps are:
  - golden fixtures and Spark backend tests;
  - Spark partition and order invariance;
  - checkpoint kill/resume identity;
  - the F3/F4 exact-parity gate;
  - historical V1 parity against the shipped reference.
- **Local guard.** Local runs refuse datasets over 2000 rows or 24 features, and more than 400 tasks.
- **Parallelism.** Inter-model only: one Spark task per (dataset, seed, protocol). Rules are never merged across
  Spark partitions.

## 8. Known limits declared before running

- Historical data use 6 features at most. Q3 and Q5 therefore cannot be answered from history; they need this run.
- For B4 datasets, FULL (and F16 when it exceeds the cap) will be RESOURCE_BLOCKED for exact arms. Feature count
  effects above 16 attributes are only observable through the GREEDY arms and the no-reduct C0/F0 arms.
- F1 needs a pooled-data reduct. It is a mechanism control, not a deployable federated method.

## 9. Local smoke runs before this freeze (not used for estimates)

| Run | Datasets | Seeds | Protocols |
|-----|----------|-------|-----------|
| run1 | PMLB:ecoli, UCI20:iris, OML51:openml_1480 | 1–2 | 3 |
| run2 | PMLB:saheart, EXT7:voting_records, PMLB:horse_colic_lesion_type | 1 | 3 |

- C1/F2 vs historical V1: exact match on 36 of 36 run1 model comparisons.
- F3/F4 vs C1: all checks passed.
- 36 unit and parity tests pass (after amendment A2).

## 10. Amendments (all before any formal run; params_sha256 unchanged)

**A1 — dataset replacement under rule R8 (2026-12-03).**
- `PMLB:horse_colic_lesion_type` is replaced by `EXT7:zoo`, in the same feature-bin cell.
- Reason: the PHASE3_FULL_V1 fixed cohort is infeasible. Once rows with numeric missing values across the full
  feature set are dropped, fewer than 2 classes remain.
- This was found by the local F6 check, which reads no outcome.
- The first reserve candidate, `PMLB:horse_colic_outcome`, failed for the same reason.
- Record: `DATASET50_REPLACEMENT_LOG.json`. Tool: `python -m phase3.replace_r8`.
- `phase3/data/HISTORICAL_REFERENCE_PILOT.csv.gz` was rebuilt for the new member.

**A2 — fail-closed execution semantics (code review, 2026-12-03). These change no analysis parameter.**
- **Exact-parity failure stops the dataset line.** When the F3/F4 == C1 check fails, the runner writes
  `STOP/<dataset>.json`. After that:
  - every later task and budget of that dataset is refused;
  - the Spark driver never resubmits it;
  - on resume, a checkpoint that records a parity failure re-raises the stop instead of being skipped.
- **Assembly excludes stopped datasets.** They are left out of every table and listed in `STOPPED_DATASETS.csv`.
- **Asymmetric blocks count as parity failures.** Pairs are checked only under orderings that schedule both
  arms (F3/F4 are not scheduled under RANDOM/NOISE). If one arm of a scheduled pair runs and the other is
  RESOURCE_BLOCKED, the result is `ASYMMETRIC_BLOCK`, a failure. The pair is NOT_EVALUATED only when both arms
  are blocked.
- **The F1 global exact reduct runs under the same per-arm timeout.**
- **RESOURCE_BLOCKED is permanent within a run directory.** It is never retried automatically.
- **Resume refuses mismatched checkpoints.** A checkpoint whose `params_sha256`, `evidence_mode` or
  `prereg_version` differs from the current run is refused.
- **The cache pickle is hashed before it is unpickled.** Its SHA-256 is recorded at FETCH time.
- **Formal compute is bound to the acceptance record.** Formal compute needs `ACCEPTANCE_RECORD.json`, with
  `status`, `params_sha256`, `commit` and `contract_sha256` all equal to the current values.

**A3 — validation-selection metric (provenance, 2026-12-03).**
- The selection metric stays validation **accuracy**, as already written in §5. This follows the 2026-11-30
  closure contract (`experiments/closure_20261130/selection.py`): accuracy is primary, balanced accuracy is
  the sensitivity, and the tie order is SV > GS > STV > FM > PS > PG.
- The earlier frozen G4 `VALIDATION_BEST` selected by validation balanced accuracy. For that reason,
  `POLICY_SELECTION_COMPARISON.csv` also reports the policy selected by validation BA, and its test
  accuracy/BA, as a sensitivity column.
- The closure contract itself is marked PROVISIONAL pending professor confirmation. If the professor chooses
  BA, the BA columns become primary. No rerun is needed, because both are computed from the same models.

**A4 — no per-row evidence in formal stages (storage; 2026-12-04, before any formal run). New prereg version v2.**
- **Why:** writing per-row evidence for every model of the pilot was estimated at about 0.7 TB. Most of that comes
  from two large datasets: openml_42769, about 375 GB, and covertype, about 218 GB. That much storage is not
  available.
- **What changes:**
  - Pilot and full stages write no per-row evidence (`ROW_EVIDENCE_BY_STAGE`).
  - Every aggregate row (model × split × variant × policy) now also stores per-state counts:
    - `n_single`, `n_conflict`, `n_no_rule`;
    - `correct_single`, `correct_conflict`, `correct_no_rule`;
    - `cand_hit_covered`, `cand_hit_conflict`.
  - Checkpoints keep only these aggregate rows and the rule tables. Estimated pilot size is 10–30 GB.
- **What stays exact:**
  - **Accuracy-gap decomposition** (§6.2: SINGLE / CONFLICT / NO_RULE contributions, state shares and
    per-state accuracy). It is computed from the counts. Both arms of a pair are scored on the same test rows, so
    gap = Σ_s (correct_s,A − correct_s,B) / n is exactly the row-level formula.
  - **Candidate recall** (overall / covered / conflict).
  - **Global vs local rule precision**, which comes from the rule tables.
  - **The F3/F4 == C1 exact-parity gate.** It still compares every per-row prediction, in memory, on every model.
- **Proof obligation (acceptance step D).** The remote acceptance stage keeps per-row evidence on its 3 small
  datasets. There, the aggregate decomposition must equal the row-level decomposition on every pair, variant and
  policy, within 1e-9. Formal compute is refused otherwise.
- **LIMITATION (declared before running).** The following are **not available** for pilot or full results:
  - **paired row transitions**: per-row counts of "A correct, B wrong", "B correct, A wrong", both correct and
    both wrong;
  - **the joint 3×3 state table** (A state × B state).
  These need the two models' predictions paired on the same row, and aggregate counts cannot recover the pairing.
  `PAIRED_PREDICTION_TRANSITIONS.csv` is therefore written as NOT_AVAILABLE in formal stages. These quantities
  exist only for the acceptance datasets and the local smoke runs, and are not formal estimates. Q1 and Q2 are
  answered with the exact decomposition, not with transitions.
