# Code inventory: original V3.1 baseline

The table below records the initial V3.1 inspection. V4 was later retrieved and merged; see `SPARK_READONLY_STATUS.md` for the verified V4 path and `KNOWN_LIMITATIONS.md` for outstanding work.

| Path | Observed role |
| --- | --- |
| `roughset/core.py`, `roughset/pipeline.py`, `roughset/reduct.py` | Frozen LEM2, pipeline and exhaustive minimum reduct reference |
| `phase3/config.py`, `exec_config.py` | Scientific/control settings and V3 execution options |
| `phase3/controls.py`, `runner.py`, `scheduler.py` | Layouts and control fitting, arm execution, admission and supervision |
| `phase3/loader.py`, `orderings.py` | Data loading and feature ordering |
| `phase3/armstore.py`, `audit_state.py`, `stage_profile.py` | Arm persistence, audit state and stage profiling |
| `phase3/fast/reduct.py`, `greedy.py`, `induce.py` | Compressed POS exact search, greedy control and fast induction wrapper |
| `v4/lem2_bitset.py`, `v4/shadow.py`, `v4/bench.py` | Not present in V3.1 checkout; a separate earlier experimental V4 branch exists |
| `phase3/fast/wide_exact.py`, `greedy_compressed.py` | Not present in this V3.1 checkout; actual V4 implementation remains uninspected |

`phase3/v5_inventory.py` is a new, read-only evidence inventory tool, not an exact solver or the requested reduct-only runner. It preserves source path, content hash and checkpoint identity; no deduplication or cross-scope reuse is inferred. Counts from separate evidence copies cannot be interpreted as independent jobs.
