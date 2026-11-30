# 2026-11-30 Low-Cost Research Continuation

**Worktree:** `D:\Desk\LEM2-worktrees\research-sprint-20261130`  
**Preserved HEAD:** `2fb5787dc31b0e04023147ff120f47e5bdeecc40`  
**Correction under review:** `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`  
**Execution boundary:** Reused completed result files, replay outputs, pilot outputs, and archived status manifests. No model training was started; no active process, historical checkpoint, or frozen baseline was changed.

## Findings

### 1. Default-class impact

The code correction fixes two behaviors in `roughset/evaluation.py`: tied majority classes were selected by row/client insertion order, and numeric labels were converted to strings. The deterministic tie rule uses `(type name, repr(label))` and preserves native label values. The existing correctness report records **15 passed** and 27 pandas FutureWarnings; this continuation did not rerun tests.

The exact before/after impact on the historical 83-dataset run is **not computable from the saved replay**. The replay and completed model result have an exact join on all 11,952 `(dataset, seed, scenario, rule variant, policy)` keys. Accuracy, Coverage, and Conflict match for every key. However, neither source stores the default class, training class counts, per-test-row predictions/truth, or per-row candidate vote scores. The addendum records old fallback accuracy/share, candidate coverage and row counts, while post-fix defaults, predictions, and accuracy are `NOT_RECOMPUTED`.

The historical, pre-fix paired replay for `A_ALL_RULES / STANDARD_VOTING` has 249 pairs (83 datasets × seeds 1–3) and mean `Fed IID − Centralized Accuracy = +2.245 pp`. This is the pre-fix gap for this sample; the post-fix gap is unknown.

An existing RIPPER fallback-source control is informative but is not a code-patch comparison. It compares native RIPPER defaults with a shared pooled-majority default. In 2,880 paired output rows, default labels differ in 1,080; for each pair, the rule hash, NoRule percentage, and Conflict percentage are unchanged. In the FIRST_MATCH subset, mean Accuracy changes by −9.889 pp Centralized, −9.333 pp Fed IID, −5.741 pp non-IID α=0.1, and −4.413 pp non-IID α=0.5 when switching from native to shared-majority fallback. FIRST_MATCH uses the default on NoRule rows only, so this control isolates fallback-source sensitivity on that subset. It does **not** estimate the deterministic tie-break patch's impact.

For this repository's FedRS scoring path, `fedrs.predict.build_context` stringifies the default and protocol scoring stringifies truth labels. Thus a native numeric type change alone does not imply a prediction/Accuracy change for ordinary single-type numeric labels in this path. The generic `roughset.evaluation` path is different. The saved historical artifacts do not identify class-tie cases, so the deterministic tie-break's real-data effect remains unknown.

### 2. Active-run source audit

At the audit, #4 was running from clean repo `/home/user/lem2_protocol`, commit `d24d1cc6b23106b7218c1516352e9639dc2c05a5`, orchestrator PID 1839. The 60/20/20 run was running from clean repo `/home/user/lem2_p602020`, commit `21ce17d5f35b69c0d99262d41276892a32d66d89`, orchestrator PID 80190. Both use the legacy default-class implementation and neither has the fix commit in its ancestry. No cross-version source mixing was found at the audit snapshot; these outputs remain explicitly pre-fix.

### 3. Dataset scope reconciliation

The counts are version- and criterion-specific; an equal count does not imply equal IDs.

| Count | Meaning and completion criterion | Version |
|---:|---|---|
| 179 | Baseline full-scale datasets with a result row in all four scenarios (Centralized, Fed IID, non-IID α=0.1 and 0.5), each with 5 seeds. | Full-scale base SHA `549174ced482ad01dd51852b2ceb77eb6f6a4674` |
| 180 | Baseline full-scale Fed IID scenario rows, each with 5 seeds. | Same full-scale base SHA |
| 183 | Baseline full-scale Centralized scenario rows, each with 5 seeds. | Same full-scale base SHA |
| 181 | Retry 44465026637 four-scenario intersection, each scenario row with 5 seeds. | Retry SHA `1d64ff0b74e90301109393bb1f575eb961a331ad` |
| 188 | Planned expanded main scope. Complete means `ok=168, failed=0` (42 seeds × 4 scenarios); 180 complete, 8 partial. | Main source SHA `56e293c7ddcaadc39d44d6e7522842c2b04b33e0` |
| 180 | The 188-scope main datasets meeting the 168-result completion criterion. | Same expanded main source |
| 186 | Planned IDs in both archived #4 and 60/20/20 status snapshots; the sets are exactly equal. Completion means 168 OK, zero not-decided. | #4 `d24d1cc…`; 60/20/20 `21ce17d…` |
| 184 / 181 | #4 completeness export has result rows for 184 planned IDs; 181 meet the 168-result completion criterion and 3 are partial. | #4 `d24d1cc…` |

Exact differences are in `DATASET_SCOPE_SET_DIFFS.csv`. Key examples:

- The two 181 sets (retry full-scale and #4 complete) overlap on 179 IDs. Retry-only: `OML51:openml_42742`, `UCI20:adult_income`. #4-only: `OML51:openml_41027`, `OML51:openml_42733`.
- Expanded-main complete 180 versus #4 complete 181 overlap on 179 IDs. Main-only: `UCI20:adult_income`. #4-only: `OML51:openml_41027`, `OML51:openml_42733`.
- The 188 expanded-main plan and 186 protocol plans overlap on 186 IDs. Main-only: `OML51:openml_1169`, `OML51:openml_42732`. Protocol planned IDs without a result row in the archived #4 completeness export: `OML51:openml_42734`, `OML51:openml_42742`.
- Baseline full-scale Fed IID 180 versus expanded-main complete 180 overlap on 179 IDs. Baseline-only: `OML51:openml_42742`; main-only: `OML51:openml_42769`.

The recorded main partial IDs are `OML51:openml_1169`, `openml_41027`, `openml_41162`, `openml_4135`, `openml_42732`, `openml_42733`, `openml_42734`, and `openml_42742`. The three partial #4 IDs are `OML51:openml_41162`, `OML51:openml_4135`, and `UCI20:adult_income`. The archived status totals are main 30,417 OK / 1,167 failed; #4 30,748 OK / 500 not decided; 60/20/20 620 OK / 30,628 not decided. These are snapshots, not live progress counters. The active process/commit audit is recorded separately.

### 4. Conflict decomposition

The replay has 11,952 unique model/policy rows: 83 datasets × seeds 1–3 × four scenarios × two rule variants × six policies. The replay omits protocol metadata; its exact key and metric match to the completed main output identifies the paired nested 64/16/20 result. Candidate Coverage was recovered by exact-key joining that completed result; it is the share of all test objects whose true class appears in the candidate decisions. All 11,952 keys match, Accuracy/Coverage/Conflict have zero mismatches, and candidate-rate × replay test rows reconstructs an integer count for all rows.

For compact interpretation, the table is the per-model mean of `A_ALL_RULES / STANDARD_VOTING` metrics. Each scenario has 249 models. Conditional metric means use only nonzero denominators; valid-model counts are shown. The full CSV retains all policies/variants and both per-model means and separately labeled pooled-count ratios.

| Scenario | Overall Conflict / Test | Conditional Conflict / Covered (valid models) | Coverage | NoRule | Default Accuracy (valid models) | Rule-covered Accuracy (valid models) | Conflict-only Accuracy (valid models) | Candidate Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Centralized | 2.345% | 4.287% (238) | 44.924% | 55.076% | 51.450% (238) | 78.150% (238) | 60.699% (113) | 37.301% |
| Fed IID | 21.405% | 29.381% (245) | 69.777% | 30.223% | 51.662% (176) | 72.977% (245) | 60.626% (217) | 58.384% |
| Non-IID α=0.1 | 72.436% | 73.608% (249) | 95.713% | 4.287% | 28.741% (27) | 57.337% (249) | 53.308% (241) | 81.336% |
| Non-IID α=0.5 | 41.292% | 45.623% (249) | 84.574% | 15.426% | 51.824% (113) | 64.506% (249) | 54.757% (235) | 69.919% |

Overall Conflict, Coverage, and NoRule use test rows as denominator. Conditional Conflict and rule-covered Accuracy use covered rows. Default Accuracy uses NoRule rows. Conflict-only Accuracy uses conflict rows. Zero denominators are `NOT_APPLICABLE`, never imputed as 0%. Non-IID α=0.1 and α=0.5 remain separate; they are not averaged together.

### 5. Wine / Breast Cancer feature evidence

The export contains **2,208 existing per-seed rows** for Wine and Breast Cancer budgets F6, F12, F13, and F30, including all available modes, scenarios, variants, and policies. It retains seed, feature set, Accuracy, Coverage, Conflict, rule count, reduct mode and per-client reduct sizes. No standard deviation is reported.

Matched seed-38 example: Fed IID, LEM2, ALL_FEATURES, `A_ALL_RULES / STANDARD_VOTING`:

| Dataset | Budget | Accuracy | Coverage | Conflict | Rules | Per-client feature count |
|---|---:|---:|---:|---:|---:|---|
| Wine | F6 | 75.000% | 97.222% | 47.222% | 28 | [6,6,6] |
| Wine | F13 (full) | 88.889% | 100.000% | 22.222% | 24 | [13,13,13] |
| Breast Cancer | F6 | 90.265% | 75.221% | 4.425% | 23 | [6,6,6] |
| Breast Cancer | F12 | 92.920% | 100.000% | 17.699% | 42 | [12,12,12] |
| Breast Cancer | F30 (full) | 92.035% | 100.000% | 18.584% | 36 | [30,30,30] |

F6 has a 10-seed mean in the existing pilot: Wine Accuracy 80.000%, Coverage 98.889%, Conflict 44.444%; Breast Cancer Accuracy 89.646%, Coverage 92.743%, Conflict 7.522%. The direct larger-budget comparisons above use seed 38 because F13/F12/F30 are single-seed artifacts. This is evidence of different dataset-specific responses, not a general feature-count effect. Breast Cancer F30's exact-reduct arm was not run; any GREEDY_POS output stays explicitly separate.

### 6. Local vs Global POS, fixed attributes

The B07 fixture fixes the same condition set (B=\{f\}) and discretization. Pooled Local POS is 10/10; Global POS is 5/10 and is a subset of pooled Local POS. Five local-only positive objects include five global-boundary objects that are positive locally. On the three-object synthetic probe, Local UNION has 66.667% coverage, 33.333% prediction Conflict, and 33.333% NoRule; Centralized has 33.333% coverage, 0% Conflict, and 66.667% NoRule. The result verifies the fixed-B training-set POS relationship and illustrates rule/coverage changes. It does not show that test Conflict or Accuracy is monotone in POS.

### 7. Literature and evidence class

`LITERATURE_MATRIX_ADDENDUM.md` adds APA/DOI or official sources, access state, question, method, definitions, supported hypotheses, and non-inferences for decision-theoretic reducts, coverage/overlap in decision sets, and rule-based federated knowledge sharing. The matrix preserves three separate labels:

- **Theory:** with fixed training universe and decision table, (B\subseteq C\) implies `POS_B(D) ⊆ POS_C(D)`.
- **Hypothesis:** local rule union, feature count, discretization, reduct mode, and rule overlap may affect coverage/conflict/Accuracy; direction is unresolved.
- **Experiment:** the values above are observed in a specific historical replay or pilot and are not generalized beyond their sample/version.

No cited theory is used to infer Test Conflict or Accuracy monotonicity.

## Remaining evidence and next resource needs

### Evidence still needed for a true pre/post Accuracy comparison

For each saved run key, retain: training row IDs and class counts; selected default class (including type); rule/support context and candidate score sets; test row ID, true label, per-policy prediction, and source commit. That supports isolated replay of (1) NoRule fallback changes, (2) conflict tie outcomes, and (3) numeric-type comparison without retraining. The current replay is insufficient; no automatic rerun was started.

### Resource plan after both active runs finish

- First fill missing feature budgets in a one-seed 64/16/20 pilot using existing seed 38 and the same nested rows: missing cells are Iris F2; Wine F2/F4/F8/F12; and Breast Cancer F2/F4/F8/F16. Existing Iris F4 and the available F6/full budgets remain reused. At one feature ordering, the 9 missing budgets × 2 reduct modes × 4 scenarios require **72 model fits**; a second ordering doubles this to **144 fits**. Each fit emits six policy × two variant evaluations.
- To compare all applicable feature budgets under both 80/20 and 60/20/20 with two feature orderings, the complete three-dataset budget matrix (Iris F2/F4; Wine F2/F4/F6/F8/F12/F13; Breast Cancer F2/F4/F6/F8/F12/F16/F30) is **480 model fits per seed across the two protocols**, before retry overhead. This is a planning count, not a run request.
- Benchmark exact-reduct runtime before allocating the Breast Cancer F30 exact arm. If it exceeds the measured time/memory budget, record `RESOURCE_BLOCKED` or `TIMEOUT`; never substitute GREEDY_POS under an exact label.
- Current read-only snapshot (2026-11-30 14:51:45 UTC): WSL has 6.0 GiB available memory (2.3 GiB free), 206 MiB swap used, load averages 9.36/9.83/9.96 on 32 logical CPUs, and 934 GiB available on its root filesystem; Windows D: has 578.22 GiB free. Both orchestrators are still active. The archived 13:38 snapshot is retained in `../RESOURCE_ASSESSMENT.csv`; this new snapshot is in `CURRENT_RESOURCE_SNAPSHOT.csv`. Defer new fits until both active workloads finish, then recheck capacity and exact-reduct runtime.

## Addendum artifacts

- `DEFAULT_CLASS_IMPACT_ANALYSIS.csv`
- `DEFAULT_CLASS_PAIRED_GAP.csv`
- `FALLBACK_SOURCE_SENSITIVITY_PILOT.csv`
- `RUNNING_EXPERIMENT_VERSION_AUDIT.csv`
- `DATASET_SCOPE_RECONCILIATION.csv`
- `DATASET_SCOPE_SET_DIFFS.csv`
- `CONFLICT_DECOMPOSITION_RECONCILED.csv`
- `CONFLICT_DECOMPOSITION_RECONCILED_SUMMARY.csv`
- `FEATURE_SCALING_WINE_BREAST_CANCER.csv`
- `CURRENT_RESOURCE_SNAPSHOT.csv`
- `LITERATURE_MATRIX_ADDENDUM.md`
- `TEACHER_REPORT_ADDENDUM.html`
- `ADDENDUM_EVIDENCE_MANIFEST.csv`
