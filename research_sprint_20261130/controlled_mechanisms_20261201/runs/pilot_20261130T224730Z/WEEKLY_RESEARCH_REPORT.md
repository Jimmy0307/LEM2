# Weekly Research Report: Mechanism Verification


## Confirmed in this controlled pilot

- Synthetic method fixtures passed: 5/5. These verify order-sensitive legacy tie outcomes, deterministic fixed tie selection, numeric label type preservation, NoRule fallback, and one mixed-type conflict-tie case.
- Real pilot rows completed: 10 model-scenario rows across 3 datasets; seed=38; protocol=NESTED_64_16_20; source rows and client assignment hashes are recorded.
- Same-B positive-region inclusion checks passed: 4 summary rows; different-B R2 comparisons are descriptive and not used to assert inclusion.
- R1 is a global-information research control and carries no federated privacy claim.

## Descriptive observations

- Iris Centralized/Fed IID gap: pre-fix=3.333 pp, fixed=3.333 pp, shift=+0.000 pp on a reconstructed seed-38 pilot with unchanged rules and support.
- Wine Centralized/Fed IID gap: pre-fix=0.000 pp, fixed=0.000 pp, shift=+0.000 pp on a reconstructed seed-38 pilot with unchanged rules and support.
- Breast Cancer Centralized/Fed IID gap: pre-fix=0.885 pp, fixed=0.885 pp, shift=+0.000 pp on a reconstructed seed-38 pilot with unchanged rules and support.
- Breast Cancer: Accuracy (percent) by mode/scenario = `{"R0_ALL_FEATURES": {"CENTRALIZED": 91.15, "FED_IID": 92.035}}`. This is a seed-38 pilot, not a multi-seed estimate.
- Iris: Accuracy (percent) by mode/scenario = `{"R0_ALL_FEATURES": {"CENTRALIZED": 90.0, "FED_IID": 93.333}, "R1_SHARED_GLOBAL_REDUCT_CONTROL": {"CENTRALIZED": 90.0, "FED_IID": 93.333}, "R2_LOCAL_EXACT_REDUCT": {"CENTRALIZED": 90.0, "FED_IID": 93.333}}`. This is a seed-38 pilot, not a multi-seed estimate.
- Wine: Accuracy (percent) by mode/scenario = `{"R0_ALL_FEATURES": {"CENTRALIZED": 88.889, "FED_IID": 88.889}}`. This is a seed-38 pilot, not a multi-seed estimate.
- Reused Wine CENTRALIZED F6 to F13: Conflict 5.556% to 11.111% (delta +5.556 pp), Accuracy 83.333% to 88.889%, seed 38. This row is historical descriptive evidence.
- Reused Wine FED_IID F6 to F13: Conflict 47.222% to 22.222% (delta -25.000 pp), Accuracy 75.000% to 88.889%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer CENTRALIZED F6 to F12: Conflict 0.000% to 2.655% (delta +2.655 pp), Accuracy 90.265% to 87.611%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer FED_IID F6 to F12: Conflict 4.425% to 17.699% (delta +13.274 pp), Accuracy 90.265% to 92.920%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer CENTRALIZED F6 to F30: Conflict 0.000% to 2.655% (delta +2.655 pp), Accuracy 90.265% to 91.150%, seed 38. This row is historical descriptive evidence.
- Reused Breast Cancer FED_IID F6 to F30: Conflict 4.425% to 18.584% (delta +14.159 pp), Accuracy 90.265% to 92.035%, seed 38. This row is historical descriptive evidence.
- New same-version Iris CENTRALIZED F2 to F4: Conflict changed by +0.000 pp; Accuracy changed by +50.000 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
- New same-version Iris FED_IID F2 to F4: Conflict changed by +6.667 pp; Accuracy changed by +36.667 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
- New same-version Wine CENTRALIZED F2 to F13: Conflict changed by +11.111 pp; Accuracy changed by +44.444 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
- New same-version Wine FED_IID F2 to F13: Conflict changed by +22.222 pp; Accuracy changed by +30.556 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
- New same-version Breast Cancer CENTRALIZED F2 to F30: Conflict changed by +2.655 pp; Accuracy changed by +24.779 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
- New same-version Breast Cancer FED_IID F2 to F30: Conflict changed by +18.584 pp; Accuracy changed by +22.124 pp. Split and client partition hashes match. This is a seed-38 controlled pilot observation.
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
  "completion": [
    {
      "Dataset": "Iris",
      "Status": "R0_R1_R2_COMPLETE"
    },
    {
      "Dataset": "Wine",
      "Status": "R0_COMPLETE_R1_R2_READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED"
    },
    {
      "Dataset": "Breast Cancer",
      "Status": "R0_COMPLETE_R1_R2_READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16"
    }
  ],
  "feature_scaling_completion": [
    {
      "Dataset": "Iris",
      "Status": "F2_TO_FULL_PAIRED_COMPLETE",
      "Feature_Budgets": [
        2,
        4
      ]
    },
    {
      "Dataset": "Wine",
      "Status": "F2_TO_FULL_PAIRED_COMPLETE",
      "Feature_Budgets": [
        2,
        13
      ]
    },
    {
      "Dataset": "Breast Cancer",
      "Status": "F2_TO_FULL_PAIRED_COMPLETE",
      "Feature_Budgets": [
        2,
        30
      ]
    }
  ],
  "model_rows": 18,
  "pos_rows": 20,
  "default_rows": 185,
  "feature_rows": 208,
  "execution_events": 17
}

See `TEACHER_REPORT_DRAFT.md`, `PROTOCOL_COMPLETION_VERIFICATION.md`, and the CSV evidence files for row-level provenance.
