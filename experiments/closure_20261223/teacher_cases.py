"""Where rows without a rule and rows with conflicting rules appear, and what becomes of them, step by step.

Both versions of the professor's protocol, the same 42 splits: A = direct 80/20 (STANDARD_VOTING);
B = 80(60/20)/20 (method chosen on the validation rows, rules re-induced from 80%).

  python -m experiments.closure_20261223.teacher_cases --out docs/research/closure_20261223/meeting/global_model
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .config import SEEDS
from .data import load
from .predict import Matcher, case_types
from .teacher_global import POLICY_NAMES, policy_accuracy, split
from .teacher_pretrain import FIXED, choose, inner_split, model


def outcome(m: tuple, rows: pd.DataFrame, target: str) -> dict:
    """Rows and correct rows of the three cases. A row without a rule is never correct."""
    _, rules, ctx, default = m
    M, y = Matcher(rules).match(rows), rows[target].astype(str).to_numpy()
    dec = np.array([str(r.decision) for r in rules], dtype=object)
    kind = case_types(M, dec)
    agree = np.isin(kind, ["Single", "Consensus"])
    agree_ok = int(sum(dec[np.argmax(M[i])] == y[i] for i in np.flatnonzero(agree)))
    acc = policy_accuracy(rules, ctx, rows, y, M, kind, default)
    total = {p: round(acc[f"acc_{p}_pct"] * len(y) / 100) for p in POLICY_NAMES}
    return {"rows": len(y), "agree": int(agree.sum()), "agree_correct": agree_ok,
            "conflict": int((kind == "Conflict").sum()), "norule": int((kind == "NoRule").sum()),
            "conflict_correct": {p: v - agree_ok for p, v in total.items()}}


def flat(seed: int, version: str, stage: str, method: str, o: dict) -> dict:
    ok = o["conflict_correct"][method]
    return {"seed": seed, "version": version, "stage": stage, "method": method,
            **{k: o[k] for k in ("rows", "agree", "agree_correct", "conflict")}, "conflict_correct": ok,
            "conflict_wrong": o["conflict"] - ok, "norule": o["norule"], "correct": o["agree_correct"] + ok}


def norule_before_and_after(m: tuple, rows: pd.DataFrame) -> dict:
    """Rows without a rule for each client's own rules and for the merged rules; distance to the nearest merged rule."""
    local, rules, _, _ = m
    alone = {f"norule_{k}_rules_only": int((~Matcher(rs).match(rows).any(axis=1)).sum()) for k, rs in local.items()}
    none = rows[~Matcher(rules).match(rows).any(axis=1)]
    missing = [min(sum(x[a] != v for a, v in r.conditions) for r in rules) for _, x in none.iterrows()]
    return {**alone, "norule_global": len(none), "norule_one_condition_short": sum(k == 1 for k in missing)}


def one(seed: int) -> tuple:
    t = load("nursery")
    df, cols, target = t.frame, list(t.features), t.target
    p80, server = split(np.arange(len(df)), np.random.default_rng(seed))
    p60, valid = inner_split(p80)
    m60, m80, test = model(df, cols, target, p60), model(df, cols, target, p80), df.iloc[server]
    v, b = outcome(m60, df.iloc[valid], target), outcome(m80, test, target)
    pick = choose({p: v["conflict_correct"][p] for p in POLICY_NAMES})            # same rows, so same order as accuracy
    return ([flat(seed, "A", "test", FIXED, b), flat(seed, "B", "validation", pick, v), flat(seed, "B", "test", pick, b)],
            {"seed": seed, **norule_before_and_after(m80, test)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(one, SEEDS))
    for name, rows in (("case_flow", [x for r in res for x in r[0]]), ("norule_origin", [r[1] for r in res])):
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False, lineterminator="\n")


if __name__ == "__main__":
    main()
