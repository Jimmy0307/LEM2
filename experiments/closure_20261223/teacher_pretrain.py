"""Professor's 80(60/20)/20 protocol on nursery, global model only, on the SAME test rows as teacher_global (80/20).

Pre-training: each client induces rules from 60% of its rows; the merged 60% model is scored on the 20% validation rows and
the best of the six voting methods is chosen (ties: TIE_ORDER, the order the project already used for this protocol).
Test, once, on the server's 20%:  M60 + chosen method;  M80 (rules from 60% + 20%) + the same method;  both with STANDARD_VOTING.
Also written: the exact reduct check and where conflicts come from, for the 80/20 version.

  python -m experiments.closure_20261223.teacher_pretrain --out docs/research/closure_20261223/meeting/global_model
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from roughset.federated import union_rules

from .config import SEEDS
from .data import load
from .lem2x import induce
from .predict import Matcher, case_types
from .teacher_global import POLICY_NAMES, owner_context, policy_accuracy, split

TIE_ORDER = ("SIMPLE_VOTING", "GLOBAL_STRENGTH", "STANDARD_VOTING", "FIRST_MATCH", "POPULATION_STANDARD",
             "POPULATION_GLOBAL")
FIXED = "STANDARD_VOTING"


def inner_split(train: dict) -> tuple:
    """Each client's 80% (already in random order) becomes 60% for rules and 20% for validation."""
    cut = {k: round(0.75 * len(v)) for k, v in train.items()}
    return {k: v[:cut[k]] for k, v in train.items()}, np.concatenate([v[cut[k]:] for k, v in train.items()])


def choose(validation: dict) -> str:
    best = max(validation.values())
    return next(p for p in TIE_ORDER if validation[p] == best)


def model(df, cols, target, parts) -> tuple:
    local = {n: list(induce(df.iloc[p], cols, target, 1.0, n).rules) for n, p in parts.items()}
    default = df.iloc[np.concatenate(list(parts.values()))][target].astype(str).value_counts()
    return local, union_rules(local), owner_context(local, df, parts, target), min(default.index[default == default.max()])


def score(m: tuple, rows: pd.DataFrame, target: str) -> dict:
    _, rules, ctx, default = m
    M, y = Matcher(rules).match(rows), rows[target].astype(str).to_numpy()
    kind = case_types(M, np.array([str(r.decision) for r in rules], dtype=object))
    acc = policy_accuracy(rules, ctx, rows, y, M, kind, default)
    return {"norule": 100 * float((kind == "NoRule").mean()), "conflict": 100 * float((kind == "Conflict").mean()),
            **{p: acc[f"acc_{p}_pct"] for p in POLICY_NAMES}}


def indispensable(d: pd.DataFrame, cols, target: str) -> dict:
    """Rows that get a different-class twin when one feature is dropped; >0 for every feature = the only reduct is all."""
    return {a: int((d.groupby([c for c in cols if c != a])[target].transform("nunique") > 1).sum()) for a in cols}


def conflict_origin(local: dict, rules, test: pd.DataFrame) -> dict:
    def two_sided(rs):
        dec = np.array([r.decision for r in rs], dtype=object)
        return np.array([len(set(dec[m])) > 1 for m in Matcher(rs).match(test)])
    merged, inside = two_sided(rules), np.any([two_sided(rs) for rs in local.values()], axis=0)
    same = defaultdict(set)
    for r in rules:
        same[tuple(sorted(r.conditions))].add(r.decision)
    return {"conflict_rows": int(merged.sum()), "conflict_already_inside_a_client": int((merged & inside).sum()),
            "conflict_only_after_merging": int((merged & ~inside).sum()),
            "same_conditions_different_decision": sum(len(v) > 1 for v in same.values())}


def one(seed: int) -> tuple:
    t = load("nursery")
    df, cols, target = t.frame, list(t.features), t.target
    p80, server = split(np.arange(len(df)), np.random.default_rng(seed))
    p60, valid = inner_split(p80)
    rows = np.concatenate([*p60.values(), valid, server])
    if len(rows) != len(df) or len(set(rows.tolist())) != len(df):
        raise AssertionError("a row is missing or repeated")
    m60, m80 = model(df, cols, target, p60), model(df, cols, target, p80)
    v, a, b = score(m60, df.iloc[valid], target), score(m60, df.iloc[server], target), score(m80, df.iloc[server], target)
    pick = choose({p: v[p] for p in POLICY_NAMES})
    row = {"seed": seed, "rows_rules_60": sum(map(len, p60.values())), "rows_validation": len(valid),
           "rows_test": len(server), "chosen": pick, **{f"val_{k}": x for k, x in v.items()},
           "rules_60": len(m60[1]), "rules_80": len(m80[1]), "test60_chosen": a[pick], "test60_fixed": a[FIXED],
           "test80_chosen": b[pick], "test80_fixed": b[FIXED], "test60_norule": a["norule"], "test80_norule": b["norule"],
           "test60_conflict": a["conflict"], "test80_conflict": b["conflict"]}
    reduct = [{"seed": seed, "training": name, "client": k, **indispensable(df.iloc[p], cols, target)}
              for name, parts in (("60%", p60), ("80%", p80)) for k, p in parts.items()]
    return row, reduct, {"seed": seed, **conflict_origin(m80[0], m80[1], df.iloc[server])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(one, SEEDS))
    tables = {"pretrain_per_seed": [r[0] for r in res], "reduct_check": [x for r in res for x in r[1]],
              "conflict_origin": [r[2] for r in res]}
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False, float_format="%.10g", lineterminator="\n")


if __name__ == "__main__":
    main()
