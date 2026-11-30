# Research Hypothesis Evaluation — 2026-12-01

## Evidence classes

- **Confirmed program defect:** earlier code review and regression report identified insertion-order-sensitive Default Class selection under class ties and conversion of numeric labels to strings in generic evaluation. Fix `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e` addresses those behaviors. The earlier report records 15 passed; this continuation did not rerun tests.
- **Verified replay accounting:** all 11,952 saved model rows have exact integer counts reconstructed from their stage rates and denominators. Both Accuracy contribution equations hold for every row. This is a result about this replay.
- **Verified fixed-condition POS fixture:** for the same condition attributes and discretization, the B07 fixture has Global POS inside pooled Local POS. This does not imply test Conflict or Accuracy monotonicity.
- **Historical description:** the Centralized/Fed IID paired stage deltas are computed from the pre-fix replay, not from corrected predictions.
- **Pilot observation:** seed-38 Wine and Breast Cancer feature changes show opposite Conflict directions; ten-seed repetitions currently cover F6 (and Iris F4), not all budgets.
- **Unverified:** real-data corrected-default impact; every-seed cross-budget hash parity; R1; missing feature budgets and alternative feature orderings; Exact Reduct F16/F30 runs and runtime; see the cap/resource assessment.

## Hypothesis evaluation

| ID | Hypothesis | Evidence | Status | Limits |
|---|---|---|---|---|
| H1 | The deterministic default fix changes real-data Accuracy. | Saved replay has no training class counts, default label/native type, row predictions, or per-row candidate scores. | **NOT TESTED ON HISTORICAL MODELS** | No corrected-vs-historical Accuracy effect can be computed. |
| H2 | Prediction stages explain the historical Centralized/Fed IID Accuracy gap. | 2,988 exact pairs decompose per model into Single-decision, Conflict, and NoRule default contributions. | **SUPPORTED FOR THIS PRE-FIX REPLAY SAMPLE** | Does not isolate induction vs rule-union causes or estimate post-fix results. |
| H3 | Increasing feature count necessarily increases Conflict. | Seed-38 ALL_FEATURES Conflict falls F6→F13 for Wine and rises F6→F12→F30 for Breast Cancer. | **UNIVERSAL DIRECTION NOT SUPPORTED BY PILOT** | One seed and one source-prefix ordering do not identify a general effect. |
| H4 | More features necessarily improve Coverage or Accuracy. | Coverage reaches 100% in larger-budget examples, but Breast Cancer Accuracy falls F12→F30. | **NOT MONOTONIC IN THIS PILOT** | Does not generalize across seeds, modes, policies, data, or protocol. |
| H5 | With fixed conditions and discretization, Global POS is within pooled Local POS. | B07 fixture: Global POS 5/10; pooled Local POS 10/10; subset check true. | **FIXTURE CHECK PASSED** | Not a comparison across reducts; no test Conflict/Accuracy inference. |
| H6 | R2 local reduct changes outcomes relative to R0 all features. | Existing matched pilot rows include R0 and R2 EXACT_REDUCT for some F4/F6/F12/F13 cells; real-data Local/Global POS absent. R1 is NOT_RUN. | **PARTIAL PILOT EVIDENCE** | Does not establish full-scale mechanism or privacy. |
| H7 | GREEDY_POS can stand in for Exact Reduct. | GREEDY_POS is stored as its own arm, including a Breast Cancer F30 pilot. | **SEPARATE HEURISTIC ARM** | It is not an Exact Minimum-cardinality Reduct and is not pooled with EXACT_REDUCT. |

## Literature alignment

See `../LITERATURE_EVIDENCE_MATRIX.md` for primary-source citations and definitions. Published theory supports formal rough-set properties; it does not prove the feature or prediction-stage hypotheses above. No claim equates Positive Region monotonicity with held-out Conflict or Accuracy monotonicity.

## Next evidence

1. Save training class counts and native default labels, row IDs/truth/predictions, ordered rule/support context, and per-row candidate scores for a bounded old/fix paired replay.
2. Wait for the active 60/20/20 run to finish, then recheck memory/CPU and benchmark exact-reduct runtime before starting new fits.
3. Fill missing feature budgets after the resource gate; use seeds 38–47 and alternative feature orderings.
4. Keep R1 as a shared-global-information control, explicitly non-private.
