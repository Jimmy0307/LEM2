# DEFECT-V31-01: `load_cached` cannot find cache entries for dataset names that contain a dot

Status: **fixed in a03c45b8 (decision D2, option A, approved 2026-12-09).**
- The pre-fix baseline is 95d908a6. The fix commit contains only the loader change, the declared equivalence and
  their tests.
- The compute fingerprint moves from db0cbf67… to 5012baf2…. Results of the old fingerprint are adopted only through
  `audit_state.DECLARED_EQUIVALENCES`, which the tests verify from git.
- Real checkpoints: on 19 datasets, 532 budget checkpoints are identical before and after the fix (0 field
  differences). GAMETES went from LOAD_FAILED to 28 complete budgets
  (`evidence/defect_fix/COMPARE_PRE_VS_POST_FIX.json`).

The analysis below is kept as written before the fix.

## 1. Symptom (reproducible)

The local cost probe ran the V3 runner for `PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1` (a DATASET50 member).
`phase3.fetch` had fetched and verified it first, writing
`prepared/PMLB__GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1.{json,pkl}`. The run produced:

```
{"tasks": 1, "complete": 0}
RUN_LOG.json: "status": "LOAD_FAILED: FileNotFoundError: [Errno 2] No such file or directory:
  '.../cache/prepared/PMLB__GAMETES_Epistasis_2_Way_20atts_0.json'", "failure_class": "PROGRAM_ERROR"
```

## 2. Cause

At `phase3/loader.py:263-265`, the path is built as
`stem = Path(cache_dir) / "prepared" / dataset.replace(":", "__", 1)`, and then the code calls
`stem.with_suffix(".json")` and `stem.with_suffix(".pkl")`. `Path.with_suffix` replaces everything after the last
`.` of the final component, so `…20atts_0.1H_EDM_1_1` becomes `…20atts_0.json`.
- `phase3.fetch` writes `f"{stem}.json"`, and `scheduler.dataset_shape` reads `+ ".json"`, so both find the file.
- Only the COMPUTE loader does not.

The same code is present in d3d772db, 31e063d3 and 528afd9e. The behaviour is fail-closed: a file is missing, or, if
a colliding file existed, the dataset name and SHA checks would refuse it. Wrong data is never loaded.

Affected names (`tests/test_phase3_v31_defect_dotted_cache.py::test_affected_names_in_frozen_lists`):

| List | Dataset | Path looked up |
|---|---|---|
| DATASET50_MANIFEST | PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1 | PMLB__GAMETES_Epistasis_2_Way_20atts_0.json |
| DATASET50_RESERVE | PMLB:GAMETES_Heterogeneity_20atts_1600_Het_0.4_0.2_75_EDM_2_001 | …_Het_0.4.json |
| DATASET50_RESERVE | PMLB:GAMETES_Epistasis_3_Way_20atts_0.2H_EDM_1_1 | …_20atts_0.json |
| DATASET50_RESERVE | PMLB:GAMETES_Epistasis_2_Way_20atts_0.4H_EDM_1_1 | …_20atts_0.json |
| DATASET50_RESERVE | PMLB:GAMETES_Heterogeneity_20atts_1600_Het_0.4_0.2_50_EDM_2_001 | …_Het_0.4.json |
| DATASET50_RESERVE | PMLB:GAMETES_Epistasis_2_Way_1000atts_0.4H_EDM_1_EDM_1_1 | …_1000atts_0.json |

Impact without the fix:
- In the V3 pilot, every task of the GAMETES dataset fails as `LOAD_FAILED` (`PROGRAM_ERROR`): 30 of the 1,500 pilot
  tasks. That is 1 of 50 datasets, 2% of tasks, which is under the contract stop rule's 5%.
- In the V3.1 audit, a sampled GAMETES budget becomes a `FAILED` job, and the audit reports BLOCKED (exit 6).
- The remote handoff must say whether the 32-budget sample contains a GAMETES budget.

## 3. Reproducer (committed)

`tests/test_phase3_v31_defect_dotted_cache.py`:
- `test_affected_names_in_frozen_lists` is a pure path check that passes today.
- `test_dotted_dataset_loads_from_a_verified_fetch_cache` was a strict xfail before the fix. It passes now, and the
  marker has been removed.

## 4. Proposed fix (`DEFECT_V31_01.patch`, verified out of tree)

```diff
-    rec = json.loads(stem.with_suffix(".json").read_text())
-    blob = stem.with_suffix(".pkl").read_bytes()
+    rec = json.loads(stem.with_name(stem.name + ".json").read_text())
+    blob = stem.with_name(stem.name + ".pkl").read_bytes()
```

Out-of-tree verification: the patched function was exec'd into `phase3.loader` and was not committed.
- GAMETES loads: 1,600 rows, 20 features, and every SHA check passes.
- iris, openml_1480 and `O3:Balance Scale` (a name with a space) load unchanged.
- For a name without a dot, `with_name(name + ".json") == with_suffix(".json")`, so the patch changes behaviour only
  for dotted names.

Why this needs a decision: `phase3/loader.py` is a compute source, so the fix changes the V3 compute fingerprint. The
legacy partial audit (producer 528afd9e) is then refused under R3 unless an equivalence is declared. Options:

| Option | Effect |
|---|---|
| A. Fix now and add a declared, tested equivalence (`loader path-only change`) to `KNOWN_PRODUCER_FINGERPRINTS` | GAMETES runs in the pilot. The partial audit stays adoptable. The equivalence rests on the argument above and on a test over all 50 + 30 reserve names. **Recommended.** |
| B. Fix after the audit completes | The audit runs on V3.1 as is. The pilot code then differs from the audited code by this patch, so remote re-acceptance is needed in any case. |
| C. Do not fix; replace GAMETES via selection rule R8 | Changes the frozen dataset list. This is a research-definition change, so not recommended. |
