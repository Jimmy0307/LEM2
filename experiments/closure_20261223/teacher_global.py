"""Professor's protocol, one dataset (UCI nursery), GLOBAL MODEL ONLY.

  1. shuffle all rows, cut into 3 equal parts, one per client   2. inside each part: 80% training, 20% to the server
  3. each client runs LEM2 on ALL its training rows with ALL features   4. global model = union of the three rule sets
  5. the server tests the global model on the three 20% parts; a row without a matching rule is WRONG
Votes: a rule's support is counted by the client(s) that produced it and uploaded with the rule (one round), as in the
run of 2026-12-21. acc_STV_all_clients_pct is the variant of the closure study: every client counts every rule.
The same is repeated on random subsets of the data to see whether the data set is large enough.

  python -m experiments.closure_20261223.teacher_global --out docs/research/closure_20261223/meeting/global_model [--old RESULTS_per_seed.csv]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from roughset.evaluation import aggregate_rule_support_context, aggregate_rule_weights, predict_with_policy
from roughset.federated import union_rules

from .config import SEEDS
from .data import load
from .predict import Matcher
from .study import baseline

SHARES = (0.1, 0.25, 0.5, 0.75, 1.0)
POLICY_NAMES = ("FIRST_MATCH", "SIMPLE_VOTING", "STANDARD_VOTING", "GLOBAL_STRENGTH", "POPULATION_STANDARD",
                "POPULATION_GLOBAL")


def split(rows: np.ndarray, rng) -> tuple:
    """3 equal random parts, then 80/20 inside each. Same RNG calls as the run of 2026-12-21."""
    train: dict = {}
    test: list = []
    for k, part in enumerate(np.array_split(rng.permutation(rows), 3), 1):
        part = rng.permutation(part)
        cut = round(0.8 * len(part))
        train[f"client{k}"], test = part[:cut], [*test, part[cut:]]
    return train, np.concatenate(test)


def owner_context(local: dict, df: pd.DataFrame, parts: dict, target: str) -> tuple:
    """(matches, supporting rows, class sizes) of every rule, counted only where the rule was induced."""
    weights, supports, sizes = {}, {}, {}
    for name, rules in local.items():
        own = df.iloc[parts[name]]
        y, matcher = own[target].astype(str).to_numpy(), Matcher(rules)
        M = matcher.match(own)
        weights[name] = {r.key: float(M[:, j].sum()) for j, r in enumerate(rules)}
        supports[name] = {r.key: {(name, int(i)) for i in np.flatnonzero(M[:, j] & (y == str(r.decision)))}
                          for j, r in enumerate(rules)}
        sizes[name] = {str(k): int(v) for k, v in own[target].astype(str).value_counts().items()}
    return (aggregate_rule_weights(weights), *aggregate_rule_support_context(supports, sizes))


def policy_accuracy(rules, ctx, test, y, M, kind, default) -> dict:
    """All six policies differ only on conflict rows; rows without a rule stay wrong."""
    agree = np.isin(kind, ["Single", "Consensus"])
    dec = np.array([str(r.decision) for r in rules], dtype=object)
    base = sum(dec[np.argmax(M[i])] == y[i] for i in np.flatnonzero(agree))
    conflict, out = np.flatnonzero(kind == "Conflict"), {}
    matched = {i: [rules[j] for j in np.flatnonzero(M[i])] for i in conflict}
    for p in POLICY_NAMES:
        ok = sum(str(predict_with_policy(test.iloc[i], matched[i], default, p, *ctx)[0]) == y[i] for i in conflict)
        out[f"acc_{p}_pct"] = 100 * (base + ok) / len(y)
    return out


def one(job) -> dict:
    seed, share = job
    t = load("nursery")
    df, cols, target = t.frame, list(t.features), t.target
    rows = np.arange(len(df))
    if share < 1:
        rows = np.random.default_rng([seed, 99]).permutation(rows)[: round(share * len(df))]
    parts, server = split(rows, np.random.default_rng(seed))
    everything = np.concatenate([*parts.values(), server])
    if len(everything) != len(rows) or set(everything.tolist()) != set(rows.tolist()):
        raise AssertionError("a row is missing or repeated")
    test = df.iloc[server].reset_index(drop=True)
    ind, rules, _, f, r = baseline(df, test, cols, target, parts)
    local = {n: list(i.rules) for n, i in ind.items()}
    glob = union_rules(local)
    if [x.key for x in glob] != [x.key for x in rules]:
        raise AssertionError("two union implementations disagree")
    y, kind = test[target].astype(str).to_numpy(), r["kind"]
    agree = np.isin(kind, ["Single", "Consensus"])
    pct = lambda m: 100 * float(m.mean())
    out = {"seed": seed, "data_share": share, "rows": len(rows), "train_rows_per_client": len(parts["client1"]),
           "test_rows": len(y), "rules": len(rules), "agree_pct": pct(agree), "conflict_pct": pct(kind == "Conflict"),
           "norule_pct": pct(kind == "NoRule"), "acc_conflict_wrong_pct": pct((r["pred"] == y) & agree)}
    ctx = owner_context(local, df, parts, target)
    return {**out, **policy_accuracy(glob, ctx, test, y, r["M"], kind, f.default),
            "acc_STV_all_clients_pct": pct(r["pred"] == y)}


def compare_old(new: pd.DataFrame, path: str) -> int:
    old = pd.read_csv(path, encoding="utf-8-sig").query("model == 'GLOBAL_3clients'").set_index("seed")
    n = new[new.data_share == 1].set_index("seed").loc[old.index]
    pairs = {"rules": "rule_count", "conflict_pct": "conflict_rate_pct", "norule_pct": "no_rule_pct",
             "acc_conflict_wrong_pct": "acc_v2_no_resolve_pct", **{f"acc_{p}_pct": f"acc_v1_{p}_pct" for p in POLICY_NAMES}}
    bad = {a: int((np.abs(n[a] - old[b]) > 1e-9).sum()) for a, b in pairs.items()}
    print("seeds differing from the 2026-12-21 run:", bad)
    return sum(bad.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--old")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    with ProcessPoolExecutor(a.workers) as ex:
        df = pd.DataFrame(ex.map(one, [(s, h) for h in SHARES for s in SEEDS]))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "per_seed.csv", index=False, float_format="%.10g", lineterminator="\n")
    s = df.drop(columns="seed").groupby("data_share").agg(["mean", "std"])
    s.columns = ["_".join(c) for c in s.columns]
    s.reset_index().to_csv(out / "summary.csv", index=False, float_format="%.6g", lineterminator="\n")
    if a.old and compare_old(df, a.old):
        raise SystemExit("results differ from the earlier run")


if __name__ == "__main__":
    main()
