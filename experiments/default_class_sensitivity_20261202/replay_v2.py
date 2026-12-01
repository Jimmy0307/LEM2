"""V1 -> V2 default-class effect on the models whose default class differs (2026-12-02).

Historical checkpoints (main / #4 / 60/20/20) store aggregates only: NO rule artifacts, so EXACT replay from
historical rules is NOT_AVAILABLE. Each affected model is RECONSTRUCTED with the frozen V1 code (harness ==
56e293c fedrs/roughset), the reconstructed V1 metrics are ASSERTED equal to the stored checkpoint (all 12 or
24 rows), and only then is the context rebuilt with the V2a / V2 default and re-scored. Label:
RECONSTRUCTED_VERIFIED. Models whose historical per-model time exceeds --max-seconds are RESOURCE_BLOCKED.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import pandas as pd

from fedrs import discretize as dz
from fedrs.induce import induce_federation, union_rules
from fedrs.metrics import scores
from fedrs.predict import POLICIES, build_context, match_matrix, resolve_scalable, variant_matrix
from harness.components import DatasetRegistry, SplitManager, feature_types, partition

from .defaults import VARIANTS

RUNS = Path("/home/user/lem2_runs")
REF = {"64_16_20": [("expanded_188_42seeds", None), ("protocol_compare_20261128", "NESTED_64_16_20")],
       "80_20": [("protocol_compare_20261128", "HOLDOUT_80_20")],
       "60_20_20": [("protocol_602020_20261130", "NESTED_60_20_20")]}
VARS = ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK")


def stored(lane, proto_name, ds, seed, sc):
    f = RUNS / lane / "checkpoints" / ds.replace(":", "__", 1) / f"seed{seed:02d}__{sc}.json"
    if not f.exists():
        return None
    out = {}
    for r in json.loads(f.read_text())["rows"]:
        if proto_name and r.get("protocol") != proto_name:
            continue
        out[(r.get("split", "test"), r["rule_variant"], r["selection_policy"])] = r["accuracy_pct"]
    return out


def score_all(frames, rules, ctx, target):
    res, preds = {}, {}
    for split, frame in frames.items():
        y = frame[target].astype(str).to_numpy()
        M = match_matrix(frame, rules)
        for v in VARS:
            mv = variant_matrix(M, ctx, v)
            for p in POLICIES:
                pr = resolve_scalable(mv, ctx, p).astype(str)
                preds[(split, v, p)] = pr
                res[(split, v, p)] = 100 * scores(y, pr)["accuracy"]
    return res, preds


ORDER = ("SIMPLE_VOTING", "GLOBAL_STRENGTH", "STANDARD_VOTING", "FIRST_MATCH", "POPULATION_STANDARD", "POPULATION_GLOBAL")


def ranking(res, split, v):
    """Six policies ordered by accuracy (ties kept together as one rank)."""
    acc = {p: res[(split, v, p)] for p in POLICIES}
    return tuple(sorted(acc, key=lambda p: (-round(acc[p], 9), p)))


def selected(res, v):
    """Validation-accuracy selection with the project tie order (PROVISIONAL contract)."""
    if ("val", v, ORDER[0]) not in res:
        return None
    best = max(res[("val", v, p)] for p in ORDER)
    return next(p for p in ORDER if best - res[("val", v, p)] <= 1e-9)


def one(h, seed, proto, sc):
    sp = SplitManager().split(h, seed, proto)
    raw = partition(sp.train, h.target, seed, sc)
    cont, cat = feature_types(h, sp.train)
    cut = dz.fit_method("EQUAL_WIDTH_3", raw, cont, h.target, cat)
    cond = dz.condition_columns(h.features, cont)
    clients = {k: dz.apply_cuts(v, cut, h.target, cat) for k, v in raw.items()}
    frames = {k: dz.apply_cuts(v, cut, h.target, cat) for k, v in (("val", sp.val), ("test", sp.test)) if len(v)}
    rules, _ = union_rules(induce_federation(clients, cond, h.target, "CLASSICAL", 1.0))
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    out, preds, defaults = {}, {}, {}
    for name, f in VARIANTS.items():
        d = f(clients, h.target)          # same input as fedrs.experiment.fit_model (discretized clients)
        defaults[name] = str(d)
        out[name], preds[name] = score_all(frames, rules, build_context(rules, pooled, h.target, d), h.target)
    return out, preds, defaults, len(rules)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--affected", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-seconds", type=float, default=600)
    a = ap.parse_args()
    aff = pd.read_csv(a.affected)
    prof = json.loads((RUNS / "schedule_profile.json").read_text())
    reg, rows, status, cache = DatasetRegistry(), [], [], {}
    for (ds, seed, proto, sc), _ in aff.groupby(["dataset", "seed", "protocol", "scenario"]):
        est = prof.get(ds, {}).get("per_model", math.inf)
        if est > a.max_seconds:
            status.append({"dataset": ds, "seed": seed, "protocol": proto, "scenario": sc, "status": "RESOURCE_BLOCKED",
                           "historical_seconds_per_model": est})
            continue
        if ds not in cache:
            cache.clear()
            cache[ds] = reg.load(ds)
        res, preds, defaults, nrules = one(cache[ds], int(seed), proto, sc)
        checked = 0
        for lane, pname in REF[proto]:
            ref = stored(lane, pname, ds, int(seed), sc)
            if ref is None:
                continue
            for k, v in ref.items():
                assert math.isclose(res["V1"][k], v, abs_tol=1e-9), ("reconstruction != checkpoint", ds, seed, proto, sc, k)
                checked += 1
        st = "RECONSTRUCTED_VERIFIED" if checked else "RECONSTRUCTED_UNVERIFIED_NO_CHECKPOINT"
        status.append({"dataset": ds, "seed": seed, "protocol": proto, "scenario": sc, "status": st, "rows_checked": checked})
        for k in res["V1"]:
            row = {"dataset": ds, "seed": seed, "protocol": proto, "scenario": sc, "split": k[0], "rule_variant": k[1],
                   "policy": k[2], "acc_V1": res["V1"][k], "default_V1": defaults["V1"], "rule_count": nrules, "status": st}
            for n in VARIANTS:
                if n == "V1":
                    continue
                row[f"default_{n}"] = defaults[n]
                row[f"acc_{n}"] = res[n][k]
                row[f"pred_rows_changed_{n}"] = int((preds[n][k] != preds["V1"][k]).sum())
                row[f"ranking_changed_{n}"] = ranking(res[n], k[0], k[1]) != ranking(res["V1"], k[0], k[1])
                row[f"val_selection_V1"] = selected(res["V1"], k[1])
                row[f"val_selection_changed_{n}"] = selected(res[n], k[1]) != selected(res["V1"], k[1])
            row["eval_rows"] = int(len(preds["V1"][k]))
            rows.append(row)
    out = Path(a.out)
    pd.DataFrame(rows).to_csv(out / "V2_EFFECT_PER_MODEL.csv", index=False)
    pd.DataFrame(status).to_csv(out / "V2_REPLAY_STATUS.csv", index=False)
    print(json.dumps(pd.DataFrame(status).status.value_counts().to_dict() if status else {}))


if __name__ == "__main__":
    main()
