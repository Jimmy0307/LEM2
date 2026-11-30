# Pilot Attempt Reconciliation

The canonical controlled pilot is `runs/pilot_20261130T225250Z/`, produced by analysis commit `27101719ed216943cac9af9b3e5bc175b24adfd1` with algorithm sources fixed at `272c94aaa721111ac0bec0918f5bf2ca45c7ec3e`.

The earlier `runs/pilot_20261130T224730Z/` was preserved without edits. Its R1/R2 metric rows had blank `Status` values because `system_descriptor()` did not mark successful result rows as `COMPLETED`. The underlying metrics were present. A corrected attempt was run in a new output directory after adding a regression test and fixing the status field.

The two attempts used the same seed, source rows, split, client partition, discretization, model configuration, and algorithm commit. Outcome columns match across all rows after excluding analysis commit, status, and measured build elapsed time. The measured elapsed times differ, as expected for separate executions. Default Class, POS, and feature scaling rows match after excluding analysis-commit provenance. The corrected attempt is the reporting source of record.

| Attempt | Analysis commit | RUN_MANIFEST SHA256 | EVIDENCE_MANIFEST SHA256 | Disposition |
|---|---|---|---|---|
| `pilot_20261130T224730Z` | `f2469683c034385da39f8046384cb4f56b7eb6f8` | `b0927bc66081e3658412653f844f118ffcd3a8ce5a1fa0b3f21deeff3c74ff08` | `3ffcb9cefa307d74dc2793add89a8b3f16186f01a923b33ea8c576068da8a878` | Preserved; superseded for reporting because successful R1/R2 rows lacked status labels |
| `pilot_20261130T225250Z` | `27101719ed216943cac9af9b3e5bc175b24adfd1` | `c28727e478156fbd1152f3fb57bfabffafdc9a08e061e1e87b1b2e9e22ac0ee8` | `d076bb6764ee2c3e6a2d1e1d4e1a2bdf82c34f59807ffc95ba36ba45299aeaf0` | Canonical; terminal status and all output hashes verified |

No historical checkpoint, #4 output, or 60/20/20 output was changed. Both pilot attempts were isolated from those historical run directories.
