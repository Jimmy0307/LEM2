"""Regression against the advisor-protocol nursery run of 2026-12-21 (42 seeds, separate script, canonical set LEM2).

Protocol there: permute all rows, cut into 3 equal parts, then 80/20 inside each part; the three 20% parts form the
server test set. The split is rebuilt here from the same RNG calls and every count must be identical.
usage: python -m experiments.closure_20261223.check_teacher_protocol <RESULTS_per_seed.csv> <out.json>
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from .data import load
from .study import baseline


def one(seed):
    t = load("nursery")
    df, cols = t.frame, list(t.features)
    rng = np.random.default_rng(seed)
    tr, te = [], []
    for idx in np.array_split(rng.permutation(len(df)), 3):
        idx = rng.permutation(idx)
        cut = int(round(0.8 * len(idx)))
        tr.append(idx[:cut])
        te.append(idx[cut:])
    test, out = df.iloc[np.concatenate(te)].reset_index(drop=True), []
    y = test["class"].to_numpy()
    for model, parts in (("GLOBAL_3clients", tr), ("CENTRAL_pooled", [np.concatenate(tr)])):
        _, rules, _, _, r = baseline(df, test, cols, "class", {f"c{i}": p for i, p in enumerate(parts)})
        single = np.isin(r["kind"], ["Single", "Consensus"])
        out.append({"seed": seed, "model": model, "rule_count": len(rules), "n_single": int(single.sum()),
                    "n_conflict": int((r["kind"] == "Conflict").sum()), "n_no_rule": int((r["kind"] == "NoRule").sum()),
                    "correct_single": int(((r["pred"] == y) & single).sum()),
                    "disjoint": len(set(np.concatenate(parts))) == sum(map(len, parts))})
    return out


if __name__ == "__main__":
    old = pd.read_csv(sys.argv[1], encoding="utf-8-sig").set_index(["seed", "model"])
    with ProcessPoolExecutor(8) as ex:
        new = pd.DataFrame([r for rows in ex.map(one, sorted(old.index.levels[0])) for r in rows])
    new = new.set_index(["seed", "model"])
    keys = ["rule_count", "n_single", "n_conflict", "n_no_rule", "correct_single"]
    diff = (new[keys] != old.loc[new.index, keys]).sum()
    res = {"cells": len(new), "all_parts_disjoint": bool(new["disjoint"].all()),
           "mismatches": {k: int(v) for k, v in diff.items()}, "PASS": bool(diff.sum() == 0 and new["disjoint"].all())}
    open(sys.argv[2], "w", encoding="utf-8", newline="\n").write(json.dumps(res, indent=1) + "\n")
    print(res)
    sys.exit(0 if res["PASS"] else 1)
