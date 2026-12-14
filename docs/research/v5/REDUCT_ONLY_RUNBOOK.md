# Experimental reduct-only workflow

This branch is not a formal research release. It loads only the existing verified Phase 3 prepared cache; it does not download, change the Census or launch pilot/full studies. The independent `LOCAL_SMOKE_CONTRACT.json` fixes the only execution mode currently implemented. The planner can cover a larger scope, but execution still applies the strict original local-smoke limits and refuses more than 400 jobs. The fixed 24-original-feature local guard is not the 54-feature scientific cap and is not an algorithmic result.

Plan only, using a new output directory outside the cache, Census and source inventory:

```text
python -m phase3.v5_reduct_only --datasets all --seeds 1 --protocols 80_20,60_20_20,64_16_20 --orderings SOURCE,MI_TRAIN,RANDOM,NOISE --budgets F2,F4,F6,F8,F12,F16,FULL --controls C1,F1,F2,F3,F4 --cache /path/to/verified/cache --out /independent/new/plan --contract docs/research/v5/LOCAL_SMOKE_CONTRACT.json --plan-only
```

The planner uses the recorded dataset inventory, omits inapplicable budgets/controls and does not create C0/F0 reducts. F1 has one pooled scope and F2/F2G have three client scopes. C1G/F2G may be requested explicitly and are recorded as GREEDY, never minimum. `scope_count_before_reuse` is not the distinct remaining job count. No cross-control/client reuse is assumed.

For a small authorized local smoke, select a small dataset, budget and controls; omit `--plan-only`, keep `--workers 1`, and set `--timeout` and `--memory-budget` within contract limits. Nonzero return indicates at least one blocked, timed-out or failed job. The parent polls process-tree RSS every 0.1 seconds; it is an operational guard, not a hard memory ceiling. Complete scopes are atomic and `--resume` checks the same plan, context, table fingerprint, implementation, Python and library versions. Unfinished solver search restarts; no search frontier is claimed. Input scope is derived from V4 layout and discretization functions. Output remains experimental, not formal acceptance.

To compare historical arms without asserting full candidate enumeration:

```text
python -m phase3.v5_reconcile --plan /independent/plan/PLAN.json --arm-inventory /readonly/census-arm-inventory.csv.gz --out /independent/recovery/REDUCT_COMPLETENESS_MATRIX.csv
```

The current 2026-12-15 evidence is reported in `CENSUS_REDUCT_RECOVERY.md`. Legacy success stores selected reducts and counts but generally not complete candidate sets. Treat its selected-only rows as evidence for review, not complete V5 results or an automatically reusable cache.
