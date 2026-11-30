# Weekly Research Sprint Report

**Period:** 2026-11-30 to 2026-12-06  
**Repository:** Jimmy0307/LEM2  
**Worktree:** D:/Desk/LEM2-worktrees/research-sprint-20261130  
**Branch:** research/centralized-iid-feature-conflict-20261130  
**Base SHA:** 21ce17d5f35b69c0d99262d41276892a32d66d89  
**Code SHA:** 272c94aaa721111ac0bec0918f5bf2ca45c7ec3e  
**Status:** interim closeout; low-cost correctness checks and prior-result analysis completed. No new full-scale or high-dimensional experiment was started.

## Executive summary

1. Centralized and Fed IID share the same split logic for a given dataset/seed. Equal-width discretization is fit on training clients only; with identical training rows, one-client and three-client cuts/transformed values match.
2. The Fed IID allocator is stratified round-robin: shuffle within each class, then allocate class rows cyclically. It balances each class count across clients, but class remainders accrue to early clients; rare classes can be absent from some clients.
3. Default-class handling had two reproducible issues: row/client insertion order could change a tied fallback, and numeric labels were coerced to strings. Both are fixed on this isolated branch after failing regression tests were created. Historical results and checkpoints were left intact.
4. B01–B07 now pass on small controlled fixtures. FIRST_MATCH is the expected client-arrival-order-sensitive policy; the other five policies were invariant over all six three-client permutations.
5. Existing paired and Layer2 checkpoints show that Fed IID can have higher Accuracy while also having higher conflict and coverage. A same-split feature pilot includes a counterexample to a universal “more features means more conflict” rule.
6. No assumption is made that Centralized always wins, Fed IID always wins, or feature growth always increases conflict.

## Phase progress

### A — Centralized / Fed IID code review

Reviewed split, partition, preprocessing, reduct, rule induction, union, global support, default class, predictors, metrics and sample pairing. The detailed 16-item audit is in CENTRALIZED_IID_CODE_REVIEW.md.

Main confirmed difference: multi-client training induces per-client reducts and rules, then unions them. Centralized runs the same reducer/inducer on one pooled training table. This changes the data available at the reduct and rule-induction stages. Equal-width cut points are pooled min/max from training clients and match centralized when the training rows match.

Historical full-scale checkpoints do not contain per-client row IDs, class counts, reducts or rules. Their actual client proportions therefore cannot be reconstructed from the checkpoint summaries copied for this sprint.

### B — Equivalence and invariance

B01–B07 all pass. The B04 fix is isolated to the new branch. The baseline output is not rewritten.

### C — Reduct ablation

- Reused seed-38–47 Layer2 outputs provide R0 ALL_FEATURES vs R2 per-client exact reduct for F4 Iris, F6 Wine and F6 Breast Cancer.
- Reused seed-38 Layer2 outputs provide R0 and R2 exact-reduct comparisons for Wine F13 and Breast Cancer F12.
- Breast Cancer F30 has ALL_FEATURES plus a separately labeled GREEDY_POS arm. It is not called an exact minimum-cardinality reduct.
- R1 shared-global-reduct is not run. It is retained in REDUCT_ABLATION_RESULTS.csv as NOT_RUN.
- A historical 181-dataset aggregate is included as a pooled mean-only row set. Its protocol, per-seed identifiers, feature identity and source commit are not in the source CSV, so those fields remain explicitly unknown.

### D — Feature scaling

Reused prior successful outputs rather than training. FEATURE_SCALING_RESULTS_PER_SEED.csv preserves per-seed pilot rows; FEATURE_SCALING_RESULTS.csv reports means only and no standard deviations. FEATURE_BUDGET_PAIR_AUDIT.csv verifies matching split row hashes and client partition hashes for seed-38 nested prefixes:

- Wine F6 → F13.
- Breast Cancer F6 → F12.
- Breast Cancer F6 → F30 for ALL_FEATURES.

Pair SHA differs by design because the feature set/preprocessing changes; the row and partition hashes are equal. One ordering (source-column prefix) was tested; alternate ordering sensitivity was not. F2, F8 and F16 were not run. Feature-scaling extensions to 80/20 and 60/20/20 are pending.

### E — Conflict decomposition

Normalized 11,952 prior replay rows from 83 datasets × seeds 1–3 into conflict/test, conflict/covered, coverage, NoRule, single-decision match rate, conflict-only accuracy, no-rule-default accuracy and covered accuracy. Zero-denominator conditional metrics are NOT_APPLICABLE. Missing candidate-coverage, rule-count, mean-length, TRUE-rule contribution and Local/Global POS fields remain marked as not in source export.

This replay export does not carry protocol, feature set or source-code head. It is therefore a bounded diagnostic sample, not full 188-dataset validation.

### F — Literature

Six requested papers were checked against publisher, conference or institutional primary records. LITERATURE_EVIDENCE_MATRIX.md includes APA citations, DOI/source links, access state, research question, method, formal definitions where applicable, and explicit non-inferences. In particular, Positive Region monotonicity is not presented as test-conflict or accuracy monotonicity.

## Current quantitative evidence

### Historical 181-dataset paired aggregate

For the six policy means, Fed IID Accuracy was +1.47 to +2.29 pp over Centralized. The same source table has Fed IID mean Coverage 46.63% vs 27.47%, NoRule 53.37% vs 72.53%, and mean rules 126.87 vs 66.61. Its conflict-rate means are 12.98% vs 1.25%.

The source table's mean_conflict_count and mean_conflict_rate_pct are not algebraically consistent with test rows. The count field is not treated as prediction-conflict rows until its definition is verified. The per-model replay uses an explicit candidate-decision definition and is reported separately.

### Prior replay diagnostic sample

Across per-model rate means for Standard Voting, A_ALL_RULES: Centralized overall conflict 2.34%, conditional conflict 4.29%, coverage 44.92%, NoRule 55.08%; Fed IID 21.41%, 29.38%, 69.78% and 30.22%, respectively. Conflict-only Accuracy was about 60.7% in both. NoRule-default Accuracy was about 51.5% in both.

### Same-row feature pilot

At seed 38, Wine Fed IID ALL_FEATURES conflict fell from 47.22% at F6 to 22.22% at F13; Accuracy rose from 75.00% to 88.89%. Breast Cancer Fed IID ALL_FEATURES conflict was 4.42% at F6, 17.70% at F12 and 18.58% at F30. These comparisons use equal split/client hashes. They establish a data-dependent response in the pilot, not a universal trend.

## Running work and resources

Read-only process and resource checks at 2026-11-30 13:38 UTC confirmed #4 and the 60/20/20 pipeline were still active. WSL reported 9.7 GiB total memory, 4.0 GiB available, 177 MiB free, 193 MiB swap used, and load averages 11.83/11.02/11.41 across 32 logical CPUs; drive D: had 579 GiB free. The snapshot is in RESOURCE_ASSESSMENT.csv. No process was stopped, no checkpoint was overwritten, and this sprint launched no training. Additional feature budgets are deferred until the active workloads finish; existing high-feature and 10-seed pilots were reused.

## Deliverables

- CENTRALIZED_IID_CODE_REVIEW.md
- CORRECTNESS_TEST_REPORT.md
- IID_PARTITION_AUDIT.csv
- DEFAULT_CLASS_AUDIT.csv
- LOCAL_GLOBAL_POS_ANALYSIS.csv
- REDUCT_ABLATION_RESULTS.csv
- FEATURE_SCALING_RESULTS.csv
- FEATURE_SCALING_RESULTS_PER_SEED.csv
- FEATURE_BUDGET_PAIR_AUDIT.csv
- FEATURE_BUDGET_STATUS.csv
- CONFLICT_DECOMPOSITION.csv
- CONFLICT_DECOMPOSITION_SUMMARY.csv
- RESOURCE_ASSESSMENT.csv
- LITERATURE_EVIDENCE_MATRIX.md
- RESEARCH_HYPOTHESES.md
- EVIDENCE_MANIFEST.csv
- This report and a linked teacher-dashboard page draft.

The full weekly sprint is not complete. Pending work includes R1 shared-global-reduct controls; broader paired R0/R2 cases; historical full-scale client row membership (IDs were not exported in the reused checkpoints); selecting representative datasets from the 188-dataset pool; alternate feature orderings; F2/F8/F16; and feature scaling under 80/20 and 60/20/20. No pending item is labeled PASS. New runs are deferred while #4 and 60/20/20 remain active; they are not marked TIMEOUT or RESOURCE_BLOCKED because those cases have not been attempted.

## Low-cost continuation update — 2026-11-30

See [the continuation report](addenda/LOW_COST_CONTINUATION_REPORT.md) and [offline teacher report draft](addenda/TEACHER_REPORT_ADDENDUM.html) for the ID-level scope reconciliation and matched replay decomposition. The replay now joins all 11,952 keys to the completed results with zero Accuracy, Coverage, or Conflict mismatches and recovers Candidate Coverage. It still lacks default-class labels and per-row predictions, so corrected-versus-historical Accuracy and the post-fix Centralized/Fed IID gap remain NOT_RECOMPUTED.

Both active pipelines were confirmed on pre-fix commits `d24d1cc6b23106b7218c1516352e9639dc2c05a5` (#4) and `21ce17d5f35b69c0d99262d41276892a32d66d89` (60/20/20). The existing test report records 15 passed. The seed-38 pilot shows Wine conflict decreasing from F6 to F13 while Breast Cancer conflict rises from F6 to F12/F30. The fixed-condition B07 check confirms Global POS is a subset of pooled Local POS and records separate Local UNION versus Centralized coverage/conflict/NoRule behavior. No broader feature-count or test-Accuracy monotonicity is inferred.
