# Weekly Research Report: Mechanism Verification


## Confirmed in this controlled pilot

- Synthetic method fixtures passed: 5/5. These verify order-sensitive legacy tie outcomes, deterministic fixed tie selection, numeric label type preservation, NoRule fallback, and one mixed-type conflict-tie case.
- Real pilot rows completed: 0 model-scenario rows across 0 datasets; seed=38; protocol=NESTED_64_16_20; source rows and client assignment hashes are recorded.
- Same-B positive-region inclusion checks passed: 0 summary rows; different-B R2 comparisons are descriptive and not used to assert inclusion.
- R1 is a global-information research control and carries no federated privacy claim.

## Descriptive observations

- Reused Wine CENTRALIZED F6 to F13: Conflict 5.556% to 11.111% (delta +5.556 pp), Accuracy 83.333% to 88.889%, seed 38. This row is historical descriptive evidence.
- Reused Wine FED_IID F6 to F13: Conflict 47.222% to 22.222% (delta -25.000 pp), Accuracy 75.000% to 88.889%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer CENTRALIZED F6 to F12: Conflict 0.000% to 2.655% (delta +2.655 pp), Accuracy 90.265% to 87.611%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer FED_IID F6 to F12: Conflict 4.425% to 17.699% (delta +13.274 pp), Accuracy 90.265% to 92.920%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer CENTRALIZED F6 to F30: Conflict 0.000% to 2.655% (delta +2.655 pp), Accuracy 90.265% to 91.150%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer FED_IID F6 to F30: Conflict 4.425% to 18.584% (delta +14.159 pp), Accuracy 90.265% to 92.035%, seed 38. This row is historical descriptive evidence.
- Reused historical Breast Cancer ALL_FEATURES / A_ALL_RULES / STANDARD_VOTING pairs: mean Conflict change = 8.186 percentage points across 4 paired records; individual directions are retained in the CSV and no universal feature monotonicity is inferred.
- Reused historical Wine ALL_FEATURES / A_ALL_RULES / STANDARD_VOTING pairs: mean Conflict change = -9.722 percentage points across 2 paired records; individual directions are retained in the CSV and no universal feature monotonicity is inferred.

## Not established

- The real-data pilot does not establish a general Centralized-versus-Fed IID winner or explain the full 83-dataset historical accuracy gap.
- Seed 38 does not establish a multi-seed feature-budget trend. Existing seeds 38-47 F6 rows are replication-only; higher-budget contrasts are principally seed 38.
- Wine F13 Exact Reduct was not newly fit while 60/20/20 remained active; its R1/R2 arms are READY_NOT_SCHEDULED. Breast Cancer F30 Exact Reduct is READY_NOT_SCHEDULED above the documented 16-feature engine cap. Neither status is a timeout.
- Missing feature budgets Wine F4/F8/F12 and Breast Cancer F4/F8/F16, alternative feature ordering, the 10-seed budget expansion, and additional algorithms remain READY_NOT_SCHEDULED. Reused historical Exact Reduct and GREEDY_POS rows remain separate from new ALL_FEATURES pairs.
- F30 GREEDY_POS is retained as its own method and is not an Exact Minimum-cardinality Reduct result.
- Historical #4 and 60/20/20 outputs remain pre-fix and are not reinterpreted as post-fix runs.

## Pilot execution

{
  "completion": [],
  "feature_scaling_completion": [],
  "model_rows": 0,
  "pos_rows": 0,
  "default_rows": 5,
  "feature_rows": 202,
  "execution_events": 1
}

See `TEACHER_REPORT_DRAFT.md`, `PROTOCOL_COMPLETION_VERIFICATION.md`, and the CSV evidence files for row-level provenance.
