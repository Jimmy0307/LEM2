# Dataset exclusion registry: provenance (2026-12-02)

`orchestrate.py` in this folder (pushed by the autopilot in d9d31cb8 / 1537d46f) calls `load_exclusions()`, which
reads `DATASET_EXCLUSION_REGISTRY.json` from this same folder. That JSON was missing from the Git tree, so running
this copy failed closed with FileNotFoundError (nothing could be scheduled, but the tool was unusable).
This commit adds the registry and its tests.

- Decision: researcher, 2026-12-02 — permanent EXCLUDED_RESOURCE_LIMIT for `OML51:openml_1169` and
  `OML51:openml_42732`; registered 188 / eligible 186 / excluded 2. No auto-scheduling, no retry after timeout,
  no retry with another protocol or algorithm, not counted as missing jobs. Un-excluding needs an explicit
  researcher authorization recorded as a new `registry_version`.
- Evidence: `docs/research/expanded_188_42seeds/status_20261128/STATUS_AND_LIMITATIONS_20261128.md`
  (main run: 167/168 TIMEOUT for each dataset at 2,700 s); local audit `03_PROTOCOL_VERIFICATION.md` §4.
- Enforcement in this folder: `orchestrate.py` removes excluded datasets before planning and refuses an explicit
  `--datasets` request for them (no override flag). Tests: `test_exclusion_registry.py`.
- Not modified (V1 frozen): the experiment `run.py` modules. A manual direct `python -m <module>.run --dataset
  OML51:openml_1169` would bypass the scheduler; the run lists `DATASETS.txt` used by every automated launcher
  contain only the 186 eligible datasets, and the Docker v2 CLI / common harness refuse excluded ids.
- Also added for reproducibility: `test_report_labels.py` (P0 #4 label gate), `25_p60_budget_guard.sh`
  (finite 60/20/20 budget), `26_v1v2_replay.sh` (V1/V2 default-class replay launcher).
- Tests run 2026-12-02 in the frozen environment (`/home/user/lem2_venv`): `test_exclusion_registry.py`,
  `test_report_labels.py`, `test_orchestrate.py`: 25 passed, 1 skipped (pre-change snapshot not in this tree).
