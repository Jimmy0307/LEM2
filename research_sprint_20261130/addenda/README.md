# Low-cost research continuation addendum

Generated 2026-11-30T14:54:27+00:00 UTC from already materialized artifacts. No model training was started and no checkpoint was read for mutation.

## Provenance

- Preserved repository HEAD: `2fb5787dc31b0e04023147ff120f47e5bdeecc40`.
- Default-class fix commit under review: `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`.
- Historical full-scale source reported by the completed result package: `56e293c7ddcaadc39d44d6e7522842c2b04b33e0`.
- Live #4 source: `d24d1cc6b23106b7218c1516352e9639dc2c05a5`; live 60/20/20 source: `21ce17d5f35b69c0d99262d41276892a32d66d89`.
- The replay contains 11,952 unique rows. All compound keys matched the 42-seed completed result; accuracy, coverage, and conflict metrics had 0, 0, and 0 mismatches respectively.

## Files

- `DEFAULT_CLASS_IMPACT_ANALYSIS.csv`: historical per-model predictions metrics with post-fix outputs explicitly `NOT_RECOMPUTED` because defaults and row predictions were not stored.
- `DEFAULT_CLASS_PAIRED_GAP.csv`: pre-fix paired Fed IID minus Centralized Accuracy by variant and policy; no post-fix gap is claimed.
- `FALLBACK_SOURCE_SENSITIVITY_PILOT.csv`: existing RIPPER native-default versus shared-majority control. It changes fallback source, not the deterministic tie-breaking patch.
- `RUNNING_EXPERIMENT_VERSION_AUDIT.csv`: source commit and default-class code path for live runs.
- `DATASET_SCOPE_RECONCILIATION.csv` and `DATASET_SCOPE_SET_DIFFS.csv`: ID-level scope crosswalk and exact ID set differences.
- `CONFLICT_DECOMPOSITION_RECONCILED.csv` and `_SUMMARY.csv`: per-model and grouped mean/pooled decomposition, retaining scenario/policy/variant.
- `FEATURE_SCALING_WINE_BREAST_CANCER.csv`: all existing Wine and Breast Cancer seed-level F6/F12/F13/F30 rows, with no STD or cross-seed inference.
- `CURRENT_RESOURCE_SNAPSHOT.csv`: read-only active-run and capacity snapshot; new fits remain deferred while workers are active.
- `LITERATURE_MATRIX_ADDENDUM.md`: additional primary-source evidence for reducts, rule coverage/overlap, and federated rule learning.
- `TEACHER_REPORT_ADDENDUM.html`: offline-only report draft. It is not published.
- `LOW_COST_CONTINUATION_REPORT.md`: results, limits, and resource needs.
- `ADDENDUM_EVIDENCE_MANIFEST.csv`: hashes for this addendum's outputs.

The B04 deterministic tie fix may affect predictions when training majority counts tie. The numeric-label type change does not by itself imply an Accuracy shift in the FedRS scoring path: the existing implementation stringifies the default in `fedrs.predict.build_context`, and protocol scoring stringifies truth labels. The generic roughset evaluator may behave differently for native numeric labels. Neither effect can be quantified for the historical 83-dataset replay without training labels/class counts and row-level predictions/candidate scores.
