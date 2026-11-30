# Live Run Completion Recheck

Observed on 2026-12-01 at approximately 07:00 UTC. This is an additive read-only status note; it does not modify historical experiment outputs or the canonical pilot manifests.

## #4 — `protocol_compare_20261128`

- The orchestrator and worker PIDs are absent. Its log records all 555/555 selected jobs started and completed with matching unique IDs, zero remaining jobs, and zero selected-job exit codes. This supports normal exit after the selected queue drained, but the OS-level exit cause is not recorded.
- The registered scope remains `INCOMPLETE`: 186/188 datasets, 31,248/31,584 models, 336 missing models (168 each for `OML51:openml_1169` and `OML51:openml_42732`), zero failure rows. The explicit selection contains only 186 IDs; no omission reason for the two IDs is recorded, so this is not full-scope completion.
- Historical source revision is `d24d1cc6b23106b7218c1516352e9639dc2c05a5`, before Default Class fix `272c94a`. No #4 artifacts were edited.

## 60/20/20 — `protocol_602020_20261130`

- The run is still active. Three direct worker jobs were live (seeds 16, 17, and 18 for `OML51:openml_42733`); the latest log shows seed 15 completed successfully, followed by seed 18 starting, with 246 jobs queued.
- Latest persisted global audit (`2026-12-01T06:56:45Z`): `INCOMPLETE`, 179/188 datasets, 30,136/31,584 models, 1,448 missing, zero failures. A subsequent `06:57:21Z` event records a four-model job completing successfully, then the next job starting; the global STATUS snapshot therefore trails live queue activity. No newer global audit was present at this recheck, so 30,136 is the latest audited count, not a claim about the exact live count.
- The active checkout is clean at pre-fix revision `21ce17d5f35b69c0d99262d41276892a32d66d89`, matching the frozen 60/20/20 baseline. It does not use fix `272c94a`.

## Resource snapshot and scheduling

- Host free RAM: 6.46 GiB; host CPU load sample: 87%.
- WSL available memory: 8.0 GiB; 1-minute load average: 3.01; D: free space: 579 GiB.
- The controlled pilot finished before this snapshot. With 60/20/20 still active and CPU load high, multi-seed feature expansion and high-dimensional Exact Reduct remain `READY_NOT_SCHEDULED`. No additional model work was started during this recheck.
