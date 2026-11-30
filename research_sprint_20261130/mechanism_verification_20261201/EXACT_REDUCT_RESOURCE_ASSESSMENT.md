# Exact Reduct Resource Assessment — 2026-12-01

## Existing pilot evidence

The Layer2 per-seed pilot contains Exact Reduct runs through F13 (Wine) and F12 (Breast Cancer), all at seed 38 for those larger budgets. Existing run manifests set `max_reduct_features=13` for these runs. The raw diagnostics record a maximum of 5,814 positive-region queries for a Wine F13 local fit and 4,097 for a Breast Cancer F12 local fit (maximum summed queries per 3-client F12 record: 11,695). The diagnostics do not retain wall-clock selection time, so these counts are work proxies, not runtime measurements.

No Breast Cancer F30 EXACT_REDUCT model exists in the reused artifacts; the F30 reduct result is a separate GREEDY_POS arm. No F16 Exact Reduct row exists either.

## Engine boundary and combinatorial upper bound

At source code commit `aa8be93eb3ec119c9aab343adef9c0f884b19c3d`, `roughset/reduct_fast.py` defines `exact_cached(..., max_features=12)` and raises if the feature count exceeds the passed limit. The saved high-feature runs set `max_reduct_features=13`; the Layer2 README documents a hard maximum of 16 features and says the F30 exact arm was deliberately not scheduled. The F16 cell is within the documented cap but has no saved result; F30 is beyond the cap. Neither status is a measured timeout. The canonical exact implementation in `roughset/reduct.py` enumerates subsets in increasing cardinality and stops after the first successful cardinality. For 30 features, if the minimum reduct size is `k`, up to `sum(C(30,j), j=0..k)` subsets may be evaluated; worst case is 2^30 = 1,073,741,824 subsets.

| Minimum reduct size k | Subsets through k for 30 features |
|---:|---:|
| 4 | 31,931 |
| 8 | 8,656,937 |
| 12 | 194,129,627 |
| 13 | 313,889,477 |
| 15 | 614,429,672 |
| 20 | 1,050,777,737 |
| 30 | 1,073,741,824 |

These are combinatorial operation-count bounds, not measured seconds or a prediction of the actual reduct size. `roughset/reduct_fast.py` lines 84–93 documents and enforces the cap; `roughset/reduct.py` lines 64–82 contains the canonical size-ordered search. The two files are unchanged between the Layer2 source commit and the preserved research source commit used here.

## Current scheduling decision

At the latest read-only WSL snapshot, the large 60/20/20 workload remained active, with 8.2 GiB available memory, 32 logical CPUs, and load average 3.07/3.08/3.24. The pilot documentation gives the exact-cache hard maximum as 16: F16 is within that limit but has no saved model; F30 is above it. No new F16/F30 job was launched while the large run remained active. The canonical F30 search has no measured runtime, and high-cardinality worst cases approach the full 1.07-billion subset space. **Decision: do not start a new high-dimensional exact fit while 60/20/20 is active.** Record F16 as `NOT_RUN_ACTIVE_WORKLOAD_AND_RESOURCE_UNMEASURED` and F30 as `NOT_RUN_ENGINE_CAP_16_AND_RESOURCE_UNMEASURED`, not TIMEOUT or completed exact results. Keep GREEDY_POS separate and never label it an Exact Minimum-cardinality Reduct.

## Evidence needed before a later F30 pilot

Wait for the active run to finish; set a per-run wall-clock and memory budget; verify exact engine semantics and feature cap; run at most one F30 dataset/seed in an isolated branch/manifest/output; capture wall time, peak memory, candidate count, POS queries, minimum reduct size, and completion status. Stop at the declared resource limit and record TIMEOUT or RESOURCE_BLOCKED only if the job is actually attempted and meets that condition.
