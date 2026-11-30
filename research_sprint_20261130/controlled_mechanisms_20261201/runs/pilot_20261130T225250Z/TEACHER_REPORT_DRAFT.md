# Offline Teacher Report Draft: Controlled Mechanism Pilot

**Status:** local controlled pilot; no publication or deployment. Historical #4 and 60/20/20 outputs retain their pre-fix code versions.

## Previously verified correctness evidence

The preceding correctness suite reported 15 passed. The confirmed defect was default-class tie selection that could depend on row/client insertion order, with numeric labels converted to strings in the legacy path. The correction is commit `272c94a`; #4 and 60/20/20 artifacts remain explicitly pre-fix. The earlier B07 fixed-attribute test verified Global POS is contained in the union of Local POS, with Global POS 5/10 and pooled Local POS 10/10 on the ten-object fixture.

## Protocol completion

See `PROTOCOL_COMPLETION_VERIFICATION.md`: #4 selected 186 of 188 registered dataset IDs; selected-queue status is verified drained, registered-scope status is incomplete. Persisted STATUS reports 186/188 datasets and 336 missing model records. PID 1839 is ABSENT; its disappearance is interpreted only from the scheduler log evidence, not PID absence alone. 60/20/20 persisted status is 179/188 datasets; checkout commit `21ce17d5f35b69c0d99262d41276892a32d66d89`, pre-fix expected `21ce17d5f35b69c0d99262d41276892a32d66d89`.

## Default Class control

The old-versus-fixed comparison reuses one R0 rule induction and its support context. Real-data rows are reconstructed seed-38 controlled pilots, not exact historical replay. Synthetic fixtures isolate tie order, numeric label type, no-rule fallback and conflict tie resolution.

| Dataset | Scenario | Reduct mode | Accuracy (%) | Coverage (%) | Conflict (%) | Rule count | Status |
|---|---|---|---:|---:|---:|---:|---|
| Iris | CENTRALIZED | R0_ALL_FEATURES | 90.000 | 93.333 | 0.000 | 4 | COMPLETED_R0_ONLY |
| Iris | FED_IID | R0_ALL_FEATURES | 93.333 | 100.000 | 10.000 | 5 | COMPLETED_R0_ONLY |
| Iris | CENTRALIZED | R2_LOCAL_EXACT_REDUCT | 90.000 | 93.333 | 0.000 | 4 | COMPLETED |
| Iris | FED_IID | R2_LOCAL_EXACT_REDUCT | 93.333 | 100.000 | 10.000 | 6 | COMPLETED |
| Iris | CENTRALIZED | R1_SHARED_GLOBAL_REDUCT_CONTROL | 90.000 | 93.333 | 0.000 | 4 | COMPLETED |
| Iris | FED_IID | R1_SHARED_GLOBAL_REDUCT_CONTROL | 93.333 | 100.000 | 10.000 | 5 | COMPLETED |
| Wine | CENTRALIZED | R0_ALL_FEATURES | 88.889 | 91.667 | 11.111 | 19 | COMPLETED_R0_ONLY |
| Wine | FED_IID | R0_ALL_FEATURES | 88.889 | 100.000 | 22.222 | 24 | COMPLETED_R0_ONLY |
| Wine | CENTRALIZED | R1_SHARED_GLOBAL_REDUCT_CONTROL |  |  |  |  | READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED |
| Wine | FED_IID | R1_SHARED_GLOBAL_REDUCT_CONTROL |  |  |  |  | READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED |
| Wine | CENTRALIZED | R2_LOCAL_EXACT_REDUCT |  |  |  |  | READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED |
| Wine | FED_IID | R2_LOCAL_EXACT_REDUCT |  |  |  |  | READY_NOT_SCHEDULED_ACTIVE_602020_HIGH_DIM_EXACT_UNMEASURED |
| Breast Cancer | CENTRALIZED | R0_ALL_FEATURES | 91.150 | 94.690 | 2.655 | 31 | COMPLETED_R0_ONLY |
| Breast Cancer | FED_IID | R0_ALL_FEATURES | 92.035 | 100.000 | 18.584 | 36 | COMPLETED_R0_ONLY |
| Breast Cancer | CENTRALIZED | R1_SHARED_GLOBAL_REDUCT_CONTROL |  |  |  |  | READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16 |
| Breast Cancer | FED_IID | R1_SHARED_GLOBAL_REDUCT_CONTROL |  |  |  |  | READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16 |
| Breast Cancer | CENTRALIZED | R2_LOCAL_EXACT_REDUCT |  |  |  |  | READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16 |
| Breast Cancer | FED_IID | R2_LOCAL_EXACT_REDUCT |  |  |  |  | READY_NOT_SCHEDULED_EXACT_FEATURE_COUNT_EXCEEDS_16 |

Accuracy and conflict are from a single seed-38 pilot and are not population-level claims.

## Local and global positive regions

`REAL_DATASET_POS_ANALYSIS.csv` tests `global POS(B) is a subset of the union of local POS_c(B)` only when B is identical. R2 uses different local reducts and is explicitly marked descriptive across different B.

## Feature scaling evidence

Reused seed-38 ALL_FEATURES pairs show Wine Fed IID Conflict fell from 47.222% at F6 to 22.222% at F13; Breast Cancer Fed IID Conflict rose from 4.425% at F6 to 17.699% at F12 and 18.584% at F30. No new Wine F13 Exact Reduct was scheduled while 60/20/20 was active; Breast Cancer Exact Reduct F30 exceeds the documented engine cap. Its separate GREEDY_POS row is not an Exact Reduct result. These are dataset- and seed-specific observations, with no universal feature-conflict direction claimed.
- New fixed-version Iris CENTRALIZED F2-to-F4 pair: Accuracy 40.000% to 90.000%; Coverage 23.333% to 93.333%; Conflict 0.000% to 0.000% (delta +0.000 pp).
- New fixed-version Iris FED_IID F2-to-F4 pair: Accuracy 56.667% to 93.333%; Coverage 56.667% to 100.000%; Conflict 3.333% to 10.000% (delta +6.667 pp).
- New fixed-version Wine CENTRALIZED F2-to-F13 pair: Accuracy 44.444% to 88.889%; Coverage 25.000% to 91.667%; Conflict 0.000% to 11.111% (delta +11.111 pp).
- New fixed-version Wine FED_IID F2-to-F13 pair: Accuracy 58.333% to 88.889%; Coverage 58.333% to 100.000%; Conflict 0.000% to 22.222% (delta +22.222 pp).
- New fixed-version Breast Cancer CENTRALIZED F2-to-F30 pair: Accuracy 66.372% to 91.150%; Coverage 3.540% to 94.690%; Conflict 0.000% to 2.655% (delta +2.655 pp).
- New fixed-version Breast Cancer FED_IID F2-to-F30 pair: Accuracy 69.912% to 92.035%; Coverage 41.593% to 100.000%; Conflict 0.000% to 18.584% (delta +18.584 pp).

## Provenance

Pilot rows carry source row hashes, split hashes, client assignment hashes, cutpoint hashes, algorithm source commit `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`, and analysis-driver commit/hash/blob attestation in `RUN_MANIFEST.json`. R1 uses global information as a research control and has no federated privacy claim.
