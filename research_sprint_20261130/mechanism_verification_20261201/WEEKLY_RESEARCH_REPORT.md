# Weekly Research Report — Mechanism Verification (2026-12-01)

**Branch:** `research/mechanism-verification-20261201`

**Analysis code commit:** `16077617278669f2df1130f485f2be710bd62a6a`

**Fix under study:** `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`

**Historical replay/result source:** `56e293c7ddcaadc39d44d6e7522842c2b04b33e0`

**Scope:** reused artifacts only. No training, prediction replay, checkpoint mutation, web publishing, push, or merge.

## Executive status

The 11,952 historical replay rows support exact integer reconstruction of overall, covered, default, single-decision, and conflict correct counts. The saved rates and denominators produce integer numerators with maximum fractional residual `4.26e-14`; both contribution equations hold for every row. All compound keys match the completed result export, with zero Accuracy, Coverage, or Conflict mismatches.

There are 2,988 exact Centralized/Fed IID pairs with equal test counts; each pair's single-decision, Conflict, and NoRule-default contribution deltas sum to its Accuracy delta. For `A_ALL_RULES / STANDARD_VOTING`, n=249 paired models: mean Centralized Accuracy 65.265%, mean Fed IID Accuracy 67.510%, and paired gap +2.245 percentage points. The mean gap decomposes into single-decision +4.462 pp, Conflict +10.665 pp, and NoRule default -12.882 pp. These are historical pre-fix values.

## Accuracy contribution decomposition

Per model, `Overall_Correct_Count = Covered_Correct_Count + Default_Correct_Count` and `Covered_Correct_Count = Single_Decision_Correct_Count + Conflict_Correct_Count`. We reconstruct each correct count from the saved within-stage accuracy and integer stage denominator. If a subset is empty, its correct count is zero and its conditional accuracy remains NOT_APPLICABLE. Contribution percentages divide by that model's Test_Count.

Paired Centralized/Fed IID differences use exact `(Dataset, Seed, Policy, Variant)` matches. The reported means are means of per-model differences, not differences of unpaired macro means. No `macro Coverage × macro Accuracy` calculation is used.

See `ACCURACY_CONTRIBUTION_DECOMPOSITION.csv`, `ACCURACY_CONTRIBUTION_PAIRED_CENTRAL_FED_IID.csv`, and `ACCURACY_CONTRIBUTION_VALIDATION.csv`.

## Default-class correction impact

The historical replay stores NoRule and Conflict counts and within-stage accuracies. It does not store training class counts, the selected default label/native type, row IDs, truth/prediction pairs, ordered rules/support context, or per-row candidate votes. Thus the historical output cannot separate class ties, row order, client order, numeric label type, NoRule fallback changes, or conflict tie-breaking. `DEFAULT_CLASS_PAIRED_IMPACT.csv` keeps post-fix predictions and Accuracy as NOT_RECOMPUTED; no estimate is filled in.

The recorded `+2.245 pp` for this policy is pre-fix only. The existing native-versus-shared fallback pilot changes the fallback source and is not a comparison of patch `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`.

## Reduct mechanism evidence

Reused `REDUCT_ABLATION_RESULTS.csv` contains 396 R0 All Features rows, 384 R2 local EXACT_REDUCT rows, 12 separate GREEDY_POS rows, and one R1 shared-global-reduct row marked NOT_RUN. R0/R2 are pilot rows, not a full 188-dataset ablation. Candidate Coverage was attached only where the source per-scenario key matched. Real-data Local POS and Global POS values were not exported and remain NOT_RECORDED.

GREEDY_POS is a separate heuristic; it is not called an Exact Minimum-cardinality Reduct. R1 is a centralized-information control only and has not been executed. It makes no federated privacy claim.


## R0 vs R2 Exact Reduct matched pilot differences

The table below reports mean per-model R2 EXACT_REDUCT minus R0 ALL_FEATURES differences for A_ALL_RULES / STANDARD_VOTING. Rows are paired at the source dataset, seed, feature budget, policy, and variant. Candidate coverage and selected reduct size are included in `REDUCT_MECHANISM_RESULTS.csv`; Local/Global POS remains unavailable for these real-data rows.

| Dataset | Budget | Seeds | Central ΔAcc pp | Fed IID ΔAcc pp | Central ΔCoverage pp | Fed IID ΔCoverage pp | Central ΔConflict pp | Fed IID ΔConflict pp | Central ΔRules | Fed IID ΔRules | Central ΔCandidate Coverage pp | Fed IID ΔCandidate Coverage pp | Central ΔReduct size | Fed IID ΔReduct size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| sklearn_breast_cancer_first12 | F12 | 1 | +0.000 | -0.885 | +0.000 | +0.000 | +0.000 | -0.885 | +0.000 | -1.000 | +0.000 | +0.000 | +0.000 | -9.000 |
| sklearn_breast_cancer_first6 | F6 | 10 | +0.000 | -0.265 | -0.088 | -0.088 | +0.000 | -0.000 | -0.200 | -0.200 | -0.088 | -0.177 | -0.200 | -1.500 |
| sklearn_iris | F4 | 10 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | +0.000 | +0.700 | +0.000 | +0.000 | -0.700 | -6.400 |
| sklearn_wine | F13 | 1 | -2.778 | +0.000 | -2.778 | +0.000 | -5.556 | +25.000 | +2.000 | +3.000 | -8.333 | +5.556 | -6.000 | -27.000 |
| sklearn_wine_first6 | F6 | 10 | +0.000 | -0.278 | +0.000 | +0.278 | +0.000 | -0.833 | +0.000 | +0.800 | +0.000 | -0.833 | +0.000 | -2.000 |

For the separate seed-38 Breast Cancer F30 GREEDY_POS arm (not Exact Reduct), GREEDY_POS minus R0 changes Centralized/Fed IID Accuracy by +1.770/-0.885 pp and Conflict by -0.885/+1.770 pp. This one-seed heuristic comparison is kept separate.

## Feature-budget evidence and data parity

The saved pair audit has 10 seed-38 comparison rows. All 10 report equal split-row hashes and equal client-partition hashes for their listed source-column-prefix pairs. This confirms only those dataset/mode/scenario comparisons. Other seeds, non-IID scenarios, and unlisted budgets remain NOT_HASH_AUDITED. The source-matrix hash changes across feature sets as expected.

Fed IID, ALL_FEATURES, `A_ALL_RULES / STANDARD_VOTING`, seed 38:

| Dataset | Budget | Accuracy % | Coverage % | Conflict % | Rule Count |
|---|---:|---:|---:|---:|---:|
| Breast Cancer | F6 | 90.265 | 75.221 | 4.425 | 23 |
| Breast Cancer | F12 | 92.920 | 100.000 | 17.699 | 42 |
| Breast Cancer | F30 | 92.035 | 100.000 | 18.584 | 36 |
| Wine | F6 | 75.000 | 97.222 | 47.222 | 28 |
| Wine | F13 | 88.889 | 100.000 | 22.222 | 24 |

Ten-seed F6 means for the same scenario/mode/policy:

| Dataset | Seeds | Mean Accuracy % | Mean Coverage % | Mean Conflict % |
|---|---:|---:|---:|---:|
| Breast Cancer | 10 | 89.646 | 92.743 | 7.522 |
| Wine | 10 | 80.000 | 98.889 | 44.444 |

Wine's seed-38 ALL_FEATURES Conflict decreases from F6 to F13; Breast Cancer's rises from F6 to F12 and F30. F12-to-F30 Breast Cancer Accuracy falls slightly while coverage stays at 100%. These one-seed source-prefix comparisons show different responses, not a general feature-count effect. The existing ten-seed repetitions cover F6 (and Iris F4), not all budgets. See `FEATURE_BUDGET_AVAILABILITY.csv`; missing cells are explicitly NOT_RUN.

## Local vs Global Positive Region

The separate B07 fixed-condition synthetic fixture reports pooled Local POS {int(pos.Local_POS_Rows)}/{int(pos.Train_Rows)} ({100*float(pos.Local_POS_Fraction):.1f}%), Global POS {int(pos.Global_POS_Rows)}/{int(pos.Train_Rows)} ({100*float(pos.Global_POS_Fraction):.1f}%), and subset check `{pos.Global_POS_Subset_Of_Pooled_Local_POS}`. It contains {int(pos.Local_Only_Positive_Objects)} local-only positive objects, including {int(pos.Global_Boundary_Objects_Local_Positive)} global-boundary objects positive locally. On its three-row probe, Local UNION has {float(pos.Local_Coverage_Rate_pct):.3f}% coverage, {float(pos.Local_Conflict_Rate_pct):.3f}% Conflict, and {float(pos.Local_NoRule_Rate_pct):.3f}% NoRule; Centralized has {float(pos.Central_Coverage_Rate_pct):.3f}%, {float(pos.Central_Conflict_Rate_pct):.3f}%, and {float(pos.Central_NoRule_Rate_pct):.3f}%, respectively. The fixture verifies the same-condition example only; POS monotonicity does not imply test Conflict or Accuracy monotonicity.

## Program defect, versions, and resources

The prior review identified insertion-order-dependent default class selection for ties and numeric-label string conversion in the generic evaluation path. Fix `{FIX}` records the deterministic/native-label correction; the prior correctness report records 15 passed. Tests were not rerun in this continuation. The active 60/20/20 pipeline remains on pre-fix commit `21ce17d5f35b69c0d99262d41276892a32d66d89`. The last recorded #4 PID is absent from the fresh process list; its completion state was not rechecked from result manifests. No outputs were mixed or rewritten.

At the read-only WSL snapshot, 60/20/20 remained active and memory available was 8.2 GiB at snapshot time; the 32-CPU load average was 3.07/3.08/3.24. Its orchestrator allows up to six jobs with a 3.5 GiB job budget and 2.0 GiB reserve. The saved exact runs use F12/F13 and the Layer2 README states a hard cap of 16; F16 is unrun and the F30 EXACT_REDUCT arm was deliberately not scheduled. The F30 artifact is GREEDY_POS only. The canonical 30-feature exact search has a worst-case 1,073,741,824 subset checks. See `EXACT_REDUCT_RESOURCE_ASSESSMENT.md` for the code boundary and measured query proxies. Given the still-active large workload and unmeasured high-dimensional exact cost, no new model or replay was started.

## Literature and conclusion class

The existing `../LITERATURE_EVIDENCE_MATRIX.md` separates published theory from research hypotheses and experiment results. Fixed-condition Positive Region monotonicity is not used to infer test Conflict or Accuracy monotonicity. The historical paired decomposition is an observed pre-fix replay result; feature-direction findings are pilot observations; corrected-default impact, R1, missing budgets, alternate orderings, and broad multi-seed feature effects remain unverified.

## Deliverables

- `ACCURACY_CONTRIBUTION_DECOMPOSITION.csv`
- `DEFAULT_CLASS_PAIRED_IMPACT.csv`
- `REDUCT_MECHANISM_RESULTS.csv`
- `FEATURE_SCALING_MULTI_SEED.csv`
- `RESEARCH_HYPOTHESIS_EVALUATION.md`
- `WEEKLY_RESEARCH_REPORT.md`
- `EXACT_REDUCT_RESOURCE_ASSESSMENT.md`
- `EVIDENCE_MANIFEST.csv`
- Offline teacher draft: `TEACHER_REPORT_DRAFT_20261201.html`
