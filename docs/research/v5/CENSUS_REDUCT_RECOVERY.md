# Read-only Census reduct recovery, 2026-12-15

The existing exploratory Census was not modified or restarted. At about 03:08 Asia/Taipei, no matching process for `ntustuser1` was visible. A read-only scan found 19,174 arm JSON files of all control types; the exact-control inventory contains 10,325 arm files and 16,205 scope/evidence records. It was streamed to `C:/Users/user/.codex-stable/worktrees/lem2-v5/census-snapshot-20261215/CENSUS_ARM_INVENTORY.csv.gz` without writing to the remote source. SHA-256: `ef5c1cbfdb2dd3e72a08e8f516632864fb2e2dd82624d36ef5e9b8d28696a09e`. Each row retains source path and source-file SHA-256. Counts are a point-in-time evidence inventory, not a verified final Census result.

The independent plan covers 11,550 applicable exact-control arms and 18,150 expected scopes before reuse. Its reconciliation, `REDUCT_COMPLETENESS_MATRIX.csv`, has:

| Evidence status | Planned exact arms |
| --- | ---: |
| Selected reduct recorded for every expected scope, complete candidate set unverified | 10,280 |
| Arm checkpoint recorded, reduct not recoverable | 45 |
| No arm checkpoint found | 1,225 |

The 16,160 recovered selected-scope records are not all-minimum candidate collections. F1's local model candidate field is not treated as the global candidate count. The 45 blocked arms are not interpreted as failed reduct searches merely because the whole arm failed. No cross-scope reuse, mathematical completeness or formal acceptance is inferred. The 1,225 missing arms are not necessarily independent jobs; only a verified reconstruction of actual discretized training inputs can establish safe deduplication or reuse.
