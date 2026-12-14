# Initial verification

Local Windows Python 3.14.2, pandas 3.0.3, numpy 2.4.6. `python -m pytest tests/test_v5_inventory.py tests/test_reduct.py -q`: 4 passed. This tests conservative classification of selected-only evidence, timeout, F1 scope, malformed evidence and non-exact controls; it does not validate V4 or establish full research parity.

Read-only scan of `D:/Desk/LEM2_REMOTE_EVIDENCE_20261209` generated `LOCAL_V31_REDUCT_INVENTORY.csv`: 2,594 selected-only scope records, 10 records with no recoverable reduct and one unreadable or unrecognized arm file. These are evidence records across existing copies, not independent completed jobs or Census counts. Source SHA-256 and identity are recorded per row. No source file was modified.

After importing V4, `tests/test_wide_exact.py tests/test_v4_lem2_bitset.py tests/test_repo_candidate.py` passed 689 tests; the V3 exact suite passed 423 tests. The V5 checkpoint and evidence inventory tests passed 7 tests, including a prepared-Parquet CLI test and 30 small randomized tables compared against the frozen exhaustive reduct reference. These results are local Windows tests and do not establish Spark acceptance or performance.

Latest V5 focused suite: 112 passed on local Windows, including exact/greedy scope preparation, per-scope resume and identity refusal, a fully guarded subprocess using a synthetic cached fixture, timeout behavior, historical arm reconciliation and 83 V4/V5 LEM2 rule/exception comparisons. Tests do not validate solver search-level resume, large datasets, real Census execution, full pipeline parity, ARM64 deployment, or formal acceptance. The synthetic fixture is a test artifact, not a real dataset result.

After adding Linux procfs monitoring, 113 tests passed on local Windows and on Spark ARM64 at `b3253fca`; the first Spark attempt had failed two CLI tests because `psutil` was absent. At `f24de3b3`, 36 additional experimental HiGHS tests passed on both platforms, including a 55-feature synthetic test. Spark logs and hashes are listed in `ENGINEERING_PROGRESS_20261215.md`. These separate test runs are not a formal acceptance or a deployment validation.
