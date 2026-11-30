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

Accuracy and conflict are from a single seed-38 pilot and are not population-level claims.

## Local and global positive regions

`REAL_DATASET_POS_ANALYSIS.csv` tests `global POS(B) is a subset of the union of local POS_c(B)` only when B is identical. R2 uses different local reducts and is explicitly marked descriptive across different B.

## Feature scaling evidence

Reused seed-38 ALL_FEATURES pairs show Wine Fed IID Conflict fell from 47.222% at F6 to 22.222% at F13; Breast Cancer Fed IID Conflict rose from 4.425% at F6 to 17.699% at F12 and 18.584% at F30. No new Wine F13 Exact Reduct was scheduled while 60/20/20 was active; Breast Cancer Exact Reduct F30 exceeds the documented engine cap. Its separate GREEDY_POS row is not an Exact Reduct result. These are dataset- and seed-specific observations, with no universal feature-conflict direction claimed.

## Provenance

Pilot rows carry source row hashes, split hashes, client assignment hashes, cutpoint hashes, algorithm source commit `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`, and analysis-driver commit/hash/blob attestation in `RUN_MANIFEST.json`. R1 uses global information as a research control and has no federated privacy claim.
