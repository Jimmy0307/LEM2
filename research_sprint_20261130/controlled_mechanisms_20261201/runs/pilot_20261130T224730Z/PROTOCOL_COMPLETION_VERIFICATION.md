# Protocol Completion Verification

Generated 2026-11-30T22:47:33+00:00 UTC. This is a read-only audit of the historical outputs.

## #4 (`protocol_compare_20261128`)

- `RUN_MANIFEST.json` registry: 188 datasets; git revision `d24d1cc6b23106b7218c1516352e9639dc2c05a5`. The full manifest object is embedded in the new evidence output; the source file remains untouched.
- `STATUS.json`: `INCOMPLETE`, 186/188 datasets, 31248/31584 model records; missing 336. Registered-scope completion verified=False.
- `COMPLETENESS.csv`: 188 dataset rows; complete=186, incomplete=2.

| dataset | cohort | expected_models | complete_models | missing_models | status |
| --- | --- | --- | --- | --- | --- |
| OML51:openml_1169 | OML51 | 168 | 0 | 168 | INCOMPLETE |
| OML51:openml_42732 | OML51 | 168 | 0 | 168 | INCOMPLETE |

- `FAILURES.csv`: 0 records. `MISSING.csv`: 336 records.

| dataset | missing_models |
| --- | --- |
| OML51:openml_1169 | 168 |
| OML51:openml_42732 | 168 |

- `DATASETS.txt` selects 186 IDs while the registered status scope lists 188. The orchestrator plan lists 186 datasets and 555 jobs; observed starts=555, unique start IDs=555, done events=555, unique start/done sets equal=True, started dataset directories equal selection=True, final-audit jobs_done=555, last remaining_jobs=0, all selected exit codes zero=True; selected-queue-drained verification=True.
- PID 1839 is `ABSENT`. The process is absent, and the log ends with a zero-remaining final audit after every selected job has a unique successful completion. This is consistent with normal scheduler exit after draining the selected queue; the log does not record the OS-level termination cause. The run remains incomplete against its registered scope; the two missing datasets are listed above, and their omission from the explicit selection has no recorded reason.
- Last orchestrator events:
`{"conflicts": [], "exit": 0, "failures": 0, "identical": 0, "job": "OML51__openml_42742/s40-40", "kind": "done", "ok": 4, "remaining_jobs": 2, "seconds": 1461.2, "source": "SOURCE_SAME", "t": "2026-12-01T02:20:12"}`
`{"conflicts": [], "exit": 0, "failures": 0, "identical": 0, "job": "OML51__openml_42742/s41-41", "kind": "done", "ok": 4, "remaining_jobs": 1, "seconds": 1400.7, "source": "SOURCE_SAME", "t": "2026-12-01T02:24:15"}`
`{"conflicts": [], "exit": 0, "failures": 0, "identical": 0, "job": "OML51__openml_42742/s42-42", "kind": "done", "ok": 4, "remaining_jobs": 0, "seconds": 1240.8, "source": "SOURCE_SAME", "t": "2026-12-01T02:27:32"}`
`{"complete_datasets": 186, "complete_models": 31248, "complete_rows": 1124928, "conflicts": 0, "datasets": 188, "expected_models": 31584, "expected_rows": 1137024, "failures": 0, "jobs_done": 555, "kind": "final_audit", "missing_models": 336, "ok": 31240, "snapshot": "", "status": "INCOMPLETE", "t": "2026-12-01T02:27:40"}`
- Standalone consolidated report candidates under the run directory: none found. There is no valid full-scope final report.

## 60/20/20 (`protocol_602020_20261130`)

- Persisted STATUS snapshot has 179/188 completed datasets and 30124/31584 completed model records; 1460 persisted missing rows; 0 failure records. The snapshot may lag newer log events.
- Latest orchestrator event: `{"est_total_gb": 3.78, "job": "OML51__openml_42733/s17-17", "kind": "start", "mem_available_gb": 8.26, "mem_gb": 1.26, "models": 4, "queued": 247, "ramping_gb": 0, "running": 3, "t": "2026-12-01T06:27:52"}`. Matching live process count=10; process details are captured in the manifest. Checkout commit: `21ce17d5f35b69c0d99262d41276892a32d66d89`; expected pre-fix baseline `21ce17d5f35b69c0d99262d41276892a32d66d89`.
- Historical #4 and 60/20/20 outputs remain on their original pre-fix versions. No checkpoint or run manifest was rewritten.

## Resource and scheduling interpretation

The current host snapshot is captured in `RESOURCE_EXECUTION_LOG.csv`. A single sequential pilot is allowed only while every guard passes. Feature multi-seed expansion and high-dimensional Exact Reduct remain `READY_NOT_SCHEDULED` while 60/20/20 is active.
