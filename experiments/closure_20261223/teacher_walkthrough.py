"""Real numbers for every step of the professor's protocol: one split followed step by step, and stage counts of all 42.

  python -m experiments.closure_20261223.teacher_walkthrough --out docs/research/closure_20261223/meeting/global_model
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from roughset import core
from roughset.evaluation import population_support_summary, predict_with_policy
from roughset.federated import union_rules

from .config import SEEDS
from .data import load
from .lem2x import induce
from .predict import Matcher
from .teacher_global import POLICY_NAMES, owner_context, split

SEED = 1


def build(seed: int):
    t = load("nursery")
    cols, target = list(t.features), t.target
    parts, server = split(np.arange(len(t.frame)), np.random.default_rng(seed))
    local = {n: list(induce(t.frame.iloc[p], cols, target, 1.0, n).rules) for n, p in parts.items()}
    return t.frame, cols, target, parts, server, local, union_rules(local)


def stage_counts(seed: int) -> dict:
    _, _, _, _, _, local, rules = build(seed)
    n = {f"rules_{k}": len(v) for k, v in local.items()}
    keys = [{r.key for r in v} for v in local.values()]
    share = pd.Series([sum(r.key in k for k in keys) for r in rules]).value_counts()
    length = [len(r.conditions) for r in rules]
    return {"seed": seed, **n, "rules_before_union": sum(n.values()), "rules_global": len(rules),
            "duplicates_removed": sum(n.values()) - len(rules),
            **{f"rules_from_{i}_clients": int(share.get(i, 0)) for i in (1, 2, 3)},
            "mean_conditions": float(np.mean(length)), "max_conditions": max(length)}


def trace(own: pd.DataFrame, cols, target, decision: str, position: int) -> dict:
    """LEM2 of roughset.core on one concept, written out for the complex number `position`."""
    data = own.reset_index(drop=True)
    universe, blocks = set(data.index), core.build_blocks(data, cols)
    B = core.lower_approximation(data, cols, target, decision)
    covered: set = set()
    for _ in range(position):
        covered |= core.build_one_complex(B, B - covered, blocks, universe)[1] & B
    G = B - covered
    T: list = []
    steps: list = []
    start = len(G)
    while not T or not core.complex_block(T, blocks, universe) <= B:
        best = core.choose_best_pair(blocks, G, T)
        steps.append({"pair": "=".join(best), "block": len(blocks[best]), "overlap_with_goal": len(blocks[best] & G)})
        T.append(best)
        G &= blocks[best]
        rows = core.complex_block(T, blocks, universe)
        steps[-1].update(rows_matching_all=len(rows), of_them_in_class=len(rows & B))
    final = core.minimize_complex(T, B, blocks, universe)
    rows = core.complex_block(final, blocks, universe)
    return {"decision": decision, "class_rows": len(B), "still_uncovered": start, "steps": steps,
            "removed_by_minimise": ["=".join(p) for p in T if p not in final], "rule": ["=".join(p) for p in final],
            "support": len(rows), "newly_covered": len(rows & (B - covered))}


def explain(row: pd.Series, matched, ctx, default: str, target: str) -> dict:
    weights, supports, sizes = ctx
    s = population_support_summary(matched, supports, sizes)
    return {"features": {k: v for k, v in row.items() if k not in (target, "__row_id__")}, "true": row[target],
            "matched": [{"rule": " 且 ".join(f"{a}={v}" for a, v in r.conditions), "decision": r.decision,
                         "clients_support": int(weights[r.key])} for r in matched],
            "scores": {d: {"rules": sum(r.decision == d for r in matched), "T": v["total_support_occurrences"],
                           "U": v["unique_population"], "N": v["class_size"]} for d, v in s.items()},
            "answers": {p: str(predict_with_policy(row, matched, default, p, *ctx)[0]) for p in POLICY_NAMES}}


def walkthrough() -> dict:
    df, cols, target, parts, server, local, rules = build(SEED)
    ctx, test = owner_context(local, df, parts, target), df.iloc[server].reset_index(drop=True)
    y, M, dec = test[target].to_numpy(), Matcher(rules).match(test), np.array([r.decision for r in rules], dtype=object)
    default = df.iloc[np.concatenate(list(parts.values()))][target].value_counts().idxmax()
    kinds = [len(set(dec[m])) for m in M]
    agree, conflict = [i for i, k in enumerate(kinds) if k == 1], [i for i, k in enumerate(kinds) if k > 1]
    matched = {i: [rules[j] for j in np.flatnonzero(M[i])] for i in range(len(test))}
    ok = {p: [i for i in conflict if str(predict_with_policy(test.iloc[i], matched[i], default, p, *ctx)[0]) == y[i]]
          for p in POLICY_NAMES}
    right, wrong = set(ok["STANDARD_VOTING"]), set(conflict) - set(ok["STANDARD_VOTING"])
    short = lambda rows: min(rows, key=lambda i: (len(matched[i]), i))                      # fewest rules, then first
    show = lambda i: explain(test.iloc[i], matched[i], ctx, default, target)
    good = [i for i in right if len({p for p in POLICY_NAMES if i in ok[p]}) < len(POLICY_NAMES)] or list(right)
    norule = [i for i, k in enumerate(kinds) if k == 0]
    by_class = {**{n: df.iloc[p][target].value_counts().to_dict() for n, p in parts.items()},
                "server_test": test[target].value_counts().to_dict()}
    recall = {c: {"rows": int((y == c).sum()), "correct": sum(y[i] == c and dec[M[i]][0] == c for i in agree)
                  + sum(y[i] == c for i in right), "norule": sum(y[i] == c for i in norule)} for c in sorted(set(y))}
    own = df.iloc[parts["client1"]]
    return {"seed": SEED, "rows": len(df), "by_class": by_class, "majority_class": default,
            "local_rules": {k: len(v) for k, v in local.items()}, "global_rules": len(rules),
            "rules_by_class": pd.Series(dec).value_counts().to_dict(),
            "lem2_first": trace(own, cols, target, "not_recom", 0), "lem2_long": trace(own, cols, target, "priority", 0),
            "test_rows": len(test), "agree": len(agree), "conflict": len(conflict), "norule": len(norule),
            "agree_correct": sum(dec[M[i]][0] == y[i] for i in agree),
            "conflict_correct": {p: len(v) for p, v in ok.items()}, "per_class_standard_voting": recall,
            "example_agree": show(short([i for i in agree if len(matched[i]) > 1])), "example_conflict": show(short(good)),
            "example_conflict_wrong": show(short(wrong)),
            "example_norule": {**test.iloc[norule[0]].drop("__row_id__").to_dict(), "closest_conditions_missing": int(min(
                sum(test.iloc[norule[0]][a] != v for a, v in r.conditions) for r in rules))}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.workers) as ex:
        w = ex.submit(walkthrough)
        pd.DataFrame(ex.map(stage_counts, SEEDS)).to_csv(out / "stage_counts.csv", index=False, float_format="%.10g",
                                                         lineterminator="\n")
        text = json.dumps(w.result(), ensure_ascii=False, indent=1, default=int)
    (out / "walkthrough_seed1.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
