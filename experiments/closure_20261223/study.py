"""One (dataset, seed) cell of the study. Pure functions: no files are written here."""
from __future__ import annotations

import json
from itertools import combinations
from time import perf_counter
from types import SimpleNamespace
from typing import Dict, Optional

import numpy as np
import pandas as pd

from fedrs.predict import POLICIES, build_context
from phase3.fast.predict import SupportBitsets, resolve_policies
from roughset.preprocessing import apply_preprocessor, fit_shared_preprocessor
from roughset.reduct import select_minimum_reduct

from . import config as C
from . import diagnose, partition
from .data import Table, load
from .lem2x import bootstrap_rules, dedup, induce, k_cover
from .predict import Matcher, fit, predict, rule_stats, scores


# ------------------------------------------------------------------ data --
def outer_split(t: Table, seed: int, group: bool = False):
    """80/20 random permutation split; group=True keeps every subject on one side."""
    n, rng = len(t.frame), np.random.default_rng([seed, 7])
    if group:
        g = t.frame["__subject__"].to_numpy()
        names = rng.permutation(np.array(sorted(set(g.tolist()))))
        test = np.isin(g, names[: max(1, round(C.TEST_SHARE * len(names)))])
    else:
        test = np.zeros(n, dtype=bool)
        test[rng.permutation(n)[: round(C.TEST_SHARE * n)]] = True
    return t.frame[~test].reset_index(drop=True), t.frame[test].reset_index(drop=True)


def discretise(t: Table, train: pd.DataFrame, test: pd.DataFrame, bins: int = C.N_BINS, features=None):
    """Shared equal-width edges from TRAINING min/max only (identical to pooling client min/max)."""
    feats = list(features or t.features)
    cont = [f for f in feats if f in t.continuous]
    cat = [f for f in feats if f not in cont]
    prep = fit_shared_preprocessor({"train": train}, feats, t.target, cont, cat, n_bins=bins)
    return apply_preprocessor(train, prep, t.target), apply_preprocessor(test, prep, t.target), prep["condition_columns"]


# ----------------------------------------------------------- rule variants --
VARIANTS = ("LEM2", "KEEP_REDUNDANT", *(f"RELAX_{x}" for x in C.TAUS), *(f"KCOVER_{k}" for k in C.KCOVER))


def local_variants(df: pd.DataFrame, cols, target: str, seed: int, source: str, names=VARIANTS):
    """All rule variants of one client. Returns ({variant: rules}, {variant: seconds}, bootstrap rule lists)."""
    t0 = perf_counter()
    base = induce(df, cols, target, 1.0, source)
    sec = {"LEM2": perf_counter() - t0}
    out = {"LEM2": base.rules, "KEEP_REDUNDANT": base.raw}
    sec["KEEP_REDUNDANT"] = sec["LEM2"]
    for tau in C.TAUS:
        if f"RELAX_{tau}" in names:
            t0 = perf_counter()
            out[f"RELAX_{tau}"] = induce(df, cols, target, tau, source).rules
            sec[f"RELAX_{tau}"] = perf_counter() - t0
    boots = []
    if any(n.startswith("KCOVER") for n in names):
        t0 = perf_counter()
        boots = bootstrap_rules(df, cols, target, C.BOOT_M, seed, source)
        pool = dedup([r for b in boots for r in b])
        y = df[target].astype(str).to_numpy()
        Mb, Mp = Matcher(base.rules).match(df), Matcher(pool).match(df)
        shared = perf_counter() - t0
        for k in C.KCOVER:
            t0 = perf_counter()
            out[f"KCOVER_{k}"] = k_cover(base.rules, pool, Mb, Mp, y, k)
            sec[f"KCOVER_{k}"] = sec["LEM2"] + shared + perf_counter() - t0
    return out, sec, boots


def settings():
    return [(v, c, p) for v in VARIANTS for c in C.CONF_GLOBAL for p in C.PARTIAL]


def evaluate_grid(variant_rules: dict, train: pd.DataFrame, test: pd.DataFrame, target: str) -> dict:
    y, out = test[target].astype(str).to_numpy(), {}
    for v, rules in variant_rules.items():
        f = fit(rules, train, target)
        counts = f.matcher.counts(test)
        for c in C.CONF_GLOBAL:
            keep = np.ones(len(rules), dtype=bool) if c is None else f.confidence >= c - 1e-12
            stats = rule_stats(f, keep)
            for p in C.PARTIAL:
                out[(v, c, p)] = {**scores(y, predict(f, counts, keep, p), f.default), **stats}
    return out


def choose(val: dict) -> dict:
    """Settings per arm from validation only. Key: correct %, then lower conflict, fewer rules, then grid order."""
    order = {s: i for i, s in enumerate(settings())}

    def best(pool):
        return min(pool, key=lambda s: (-round(val[s]["correct_pct"], 9), val[s]["conflict_pct"], val[s]["rules"],
                                        order[s]))
    S = list(val)
    top = best(S)
    near = [s for s in S if val[s]["correct_pct"] >= val[top]["correct_pct"] - C.LOW_CONFLICT_SLACK_PP - 1e-9]
    return {
        "A_BASELINE": ("LEM2", None, None),
        "B1_KEEP_REDUNDANT": ("KEEP_REDUNDANT", None, None),
        "B2_RELAXED": best([s for s in S if s[0].startswith("RELAX") and s[1:] == (None, None)]),
        "C1_KCOVER": best([s for s in S if s[0].startswith("KCOVER") and s[1:] == (None, None)]),
        "C2_PARTIAL_MATCH": best([s for s in S if s[0] == "LEM2" and s[1] is None and s[2] is not None]),
        "D_GLOBAL_CONF": best([s for s in S if s[0] == "LEM2" and s[1] is not None and s[2] is None]),
        "E1_MAX_CORRECT": top,
        "E2_LOW_CONFLICT": min(near, key=lambda s: (val[s]["conflict_pct"], -val[s]["correct_pct"], val[s]["rules"],
                                                    order[s])),
    }


def merge(per_client: list) -> dict:
    return {v: dedup([r for d in per_client for r in d[v]]) for v in per_client[0]}


def strategy_arms(train, test, cols, target, parts, seed):
    """Inner split -> validation choice -> refit on all client training rows -> one test evaluation per arm."""
    rng = np.random.default_rng([seed, 11])
    fits, vals = {}, []
    for name, p in parts.items():
        q = rng.permutation(p)
        cut = max(1, round(C.VAL_SHARE * len(q)))
        vals.append(q[:cut])
        fits[name] = q[cut:]
    inner_train = train.iloc[np.concatenate(list(fits.values()))].reset_index(drop=True)
    inner_val = train.iloc[np.concatenate(vals)].reset_index(drop=True)
    inner = merge([local_variants(train.iloc[q], cols, target, seed, n)[0] for n, q in fits.items()])
    val = evaluate_grid(inner, inner_train, inner_val, target)
    arms = choose(val)
    full = {n: local_variants(train.iloc[p], cols, target, seed, n) for n, p in parts.items()}
    pooled = train.iloc[np.concatenate(list(parts.values()))].reset_index(drop=True)
    tst = evaluate_grid(merge([full[n][0] for n in parts]), pooled, test, target)
    seconds = {v: max(full[n][1][v] for n in parts) for v in VARIANTS}      # clients run in parallel
    as_row = lambda s: {"variant": s[0], "conf_global": s[1], "partial": s[2]}
    rows = [{"arm": a, **as_row(s), "induction_s": seconds[s[0]], "val_correct_pct": val[s]["correct_pct"], **tst[s]}
            for a, s in arms.items()]
    grid = [{**as_row(s), **{f"val_{k}": val[s][k] for k in ("correct_pct", "conflict_pct", "answered_pct")},
             **{k: tst[s][k] for k in ("correct_pct", "answered_pct", "match_coverage_pct", "norule_pct",
                                       "conflict_pct", "selective_acc_pct", "rules")}} for s in tst]
    return rows, grid, full


# --------------------------------------------------------------- baseline --
def baseline(train, test, cols, target, parts):
    """Classical LEM2 per client, UNION, STANDARD_VOTING. Keeps every intermediate object for the diagnosis."""
    local = {n: induce(train.iloc[p], cols, target, 1.0, n) for n, p in parts.items()}
    rules = dedup([r for i in local.values() for r in i.rules])
    pooled = train.iloc[np.concatenate(list(parts.values()))].reset_index(drop=True)
    f = fit(rules, pooled, target)
    return local, rules, pooled, f, predict(f, f.matcher.counts(test))


def comm(rules_local, stats) -> dict:
    up = sum(rule_stats_bytes(r) for r in rules_local)
    return {"upload_bytes": up, "count_round_bytes": 3 * stats["rule_bytes"] + 3 * 2 * 8 * stats["rules"]}


def rule_stats_bytes(rules) -> int:
    return sum(len(json.dumps([list(map(str, c)) for c in r.conditions] + [str(r.decision)]).encode()) for r in rules)


def policy_rows(rules, pooled, test, target, f, M) -> list:
    ctx = build_context(rules, pooled, target, f.default)
    preds = resolve_policies(M, ctx, POLICIES, SupportBitsets(ctx), SimpleNamespace(single_dedup=True,
                             bitset_support=True))
    y, hit = test[target].astype(str).to_numpy(), M.any(axis=1)
    return [{"policy": p, "correct_pct": 100 * float(((np.asarray(v, dtype=object) == y) & hit).mean())}
            for p, v in preds.items()]


def contributions(local, train, test, cols, target, parts) -> list:
    """All client subsets: coverage and correct %. Shapley and leave-one-out values are derived in analyze.py."""
    y, out, names = test[target].astype(str).to_numpy(), [], list(parts)
    for k in range(1, len(names) + 1):
        for sub in combinations(names, k):
            rules = dedup([r for n in sub for r in local[n].rules])
            f = fit(rules, train.iloc[np.concatenate([parts[n] for n in sub])], target)
            s = scores(y, predict(f, f.matcher.counts(test)), f.default)
            out.append({"subset": "+".join(n[-1] for n in sub), "k": k, "rows": sum(len(parts[n]) for n in sub),
                        "rules": len(rules), **{m: s[m] for m in ("match_coverage_pct", "norule_pct", "conflict_pct",
                        "correct_pct", "selective_acc_pct", "balanced_acc_pct", "macro_f1_pct")}})
    return out


def diagnose_cell(train, test, cols, target, parts, local, f, res, central_any):
    tr, tx = diagnose.encode(train, test, cols)
    ytr = pd.factorize(train[target].astype(str))[0]
    labels = pd.unique(train[target].astype(str))
    raw_any = np.zeros(len(test), dtype=bool)
    local_any = np.zeros(len(test), dtype=bool)
    for i in local.values():
        raw_any |= Matcher(i.raw).match(test).any(axis=1)
        local_any |= Matcher(i.rules).match(test).any(axis=1)
    union_any = res["M"].any(axis=1)
    if not np.array_equal(local_any, union_any):
        raise AssertionError("T1 violated: UNION coverage differs from the union of local coverages")
    schema_ok = all(train[c].dtype == test[c].dtype for c in cols)
    rows = np.flatnonzero(res["kind"] == "NoRule")
    rec = diagnose.attribute(tx, tr, ytr, parts, rows, raw_any, local_any, central_any, schema_ok)
    y = test[target].astype(str).to_numpy()
    owned_all = len(np.unique(np.concatenate(list(parts.values())))) == len(train)      # premise of T2
    for i, r in zip(rows, rec):
        d = r.pop("best_decision")
        r.update(row_id=int(test["__row_id__"].iloc[i]),
                 best_missed_rule_correct=bool(d >= 0 and labels[d] == y[i]))
        if owned_all and r["pooled_certain_rule_exists"] and not r["SELECTION_LOSS"]:
            raise AssertionError("T2 violated: pooled oracle covers a row no client oracle covers")
    funnel = {"oracle_certain_pct": 100 * (1 - sum(r["cause"] == "CERTAINTY_LIMIT" for r in rec) / len(test)),
              "raw_pct": 100 * float(raw_any.mean()), "local_union_pct": 100 * float(local_any.mean()),
              "union_pct": 100 * float(union_any.mean()),
              "unambiguous_pct": 100 * float(np.isin(res["kind"], ["Single", "Consensus"]).mean()),
              "correct_pct": 100 * float((res["pred"] == y).mean()),
              "raw_rules": sum(len(i.raw) for i in local.values()),
              "local_rules": sum(len(i.rules) for i in local.values()), "union_rules": len(f.matcher.rules)}
    return rec, funnel


def provenance(local, rules, f, res, y) -> Dict[str, Optional[float]]:
    """Rules by number of producing clients, and test rows only one client's rules can match."""
    keys = {n: {r.key for r in i.rules} for n, i in local.items()}
    src = np.array([sum(r.key in k for k in keys.values()) for r in rules])
    own = np.column_stack([res["M"][:, [r.key in k for r in rules]].any(axis=1) for k in keys.values()])
    only = own.sum(axis=1) == 1
    conf = f.confidence
    out: Dict[str, Optional[float]] = {f"rules_from_{k}_clients_pct": 100 * float((src == k).mean()) for k in (1, 2, 3)}
    out.update({f"conf_global_src{k}": float(conf[src == k].mean()) if (src == k).any() else None for k in (1, 2, 3)})
    out.update(rows_covered_by_one_client_pct=100 * float(only.mean()),
               rows_covered_by_one_client_acc_pct=100 * float((res["pred"] == y)[only].mean()) if only.any() else None)
    return out


def stability(full: dict, train, parts, cols, target, f) -> list:
    """E6: share of a client's LEM2 rules that reappear exactly in m within-client bootstrap runs."""
    conf = {r.key: c for r, c in zip(f.matcher.rules, f.confidence)}
    out = []
    for n, (variants, _, boots) in full.items():
        rules = variants["LEM2"]
        keys = [{r.key for r in b} for b in boots]
        freq = np.array([np.mean([r.key in k for k in keys]) for r in rules])
        sup = Matcher(rules).match(train.iloc[parts[n]]).sum(axis=0)
        g = np.array([conf[r.key] for r in rules])
        for lo, hi in ((1, 1), (2, 4), (5, 9), (10, 10 ** 9)):
            m = (sup >= lo) & (sup <= hi)
            if m.any():
                out.append({"client": n, "support_bin": f"{lo}-{hi}" if hi < 10 ** 9 else f"{lo}+",
                            "n_rules": int(m.sum()), "stability": float(freq[m].mean()),
                            "conf_global": float(g[m].mean())})
    return out


# ------------------------------------------------------------------ cells --
def main_cell(name: str, seed: int) -> dict:
    t = load(name)
    raw_tr, raw_te = outer_split(t, seed)
    if set(raw_tr["__row_id__"]) & set(raw_te["__row_id__"]):
        raise AssertionError("train/test overlap")
    train, test, cols = discretise(t, raw_tr, raw_te)
    y, tgt = test[t.target].astype(str).to_numpy(), t.target
    out: Dict[str, list] = {k: [] for k in ("partition", "models", "policies", "strategies", "grid", "causes", "funnel",
                                            "subsets", "provenance", "stability", "cases")}
    t0 = perf_counter()
    whole = {"Central": np.arange(len(train))}
    _, crules, cpool, cf, cres = baseline(train, test, cols, tgt, whole)
    csec = perf_counter() - t0
    out["models"].append({"regime": "NONE", "model": "CENTRAL", "train_rows": len(train), "seconds": csec,
                          **scores(y, cres, cf.default), **rule_stats(cf)})
    out["policies"] += [{"regime": "NONE", **r} for r in policy_rows(crules, cpool, test, tgt, cf, cres["M"])]
    central_any = cres["M"].any(axis=1)
    for regime in C.REGIMES:
        try:
            parts = partition.make(regime, train, tgt, seed, C.N_CLIENTS)
        except ValueError as e:                       # recorded, never replaced by another draw
            out["partition"].append({"regime": regime, "error": str(e)})
            continue
        a = partition.audit(parts, train, cols, tgt)
        out["partition"].append({"regime": regime, **a, "sizes": "/".join(map(str, a["sizes"]))})
        if regime != "OVERLAP_BOOT" and a["row_status"] != "ROW_DISJOINT_VERIFIED":
            raise AssertionError(f"{regime}: ownership invariant violated")
        t0 = perf_counter()
        local, rules, pooled, f, res = baseline(train, test, cols, tgt, parts)
        sec = perf_counter() - t0
        st = rule_stats(f)
        out["models"].append({"regime": regime, "model": "FEDERATED", "train_rows": len(pooled), "seconds": sec,
                              **scores(y, res, f.default), **st, **comm([i.rules for i in local.values()], st)})
        for n, p in parts.items():
            lf = fit(local[n].rules, train.iloc[p], tgt)
            out["models"].append({"regime": regime, "model": f"LOCAL_{n[-1]}", "train_rows": len(p),
                                  **scores(y, predict(lf, lf.matcher.counts(test)), lf.default), **rule_stats(lf)})
        rec, fun = diagnose_cell(train, test, cols, tgt, parts, local, f, res, central_any)
        out["funnel"].append({"regime": regime, **fun})
        if regime == "RANDOM_PERM":
            seen = {r["row_id"]: r for r in rec}
            out["cases"] = [{"row_id": int(i), "kind": k, "n_match": int(m), "correct": bool(p == u), "tie": bool(tie),
                             **{q: seen.get(int(i), {}).get(q) for q in ("cause", "best_support", "unseen_value",
                                "profile_in_train", "central_rule_matches", "best_missed_rule_correct")}}
                            for i, k, m, p, u, tie in zip(test["__row_id__"], res["kind"], res["M"].sum(axis=1),
                                                          res["pred"], y, res["tie"])]
        out["causes"] += [{"regime": regime, **r} for r in rec]
        if regime in C.STRATEGY_REGIMES:
            out["policies"] += [{"regime": regime, **r} for r in policy_rows(rules, pooled, test, tgt, f, res["M"])]
            out["subsets"] += [{"regime": regime, **r} for r in contributions(local, train, test, cols, tgt, parts)]
            out["provenance"].append({"regime": regime, **provenance(local, rules, f, res, y)})
            rows, grid, full = strategy_arms(train, test, cols, tgt, parts, seed)
            out["strategies"] += [{"regime": regime, "model": "FEDERATED", **r} for r in rows]
            out["grid"] += [{"regime": regime, "model": "FEDERATED", **r} for r in grid]
            if regime == "RANDOM_PERM":
                out["stability"] = stability(full, train, parts, cols, tgt, f)
    rows, grid, _ = strategy_arms(train, test, cols, tgt, whole, seed)
    out["strategies"] += [{"regime": "NONE", "model": "CENTRAL", **r} for r in rows]
    out["grid"] += [{"regime": "NONE", "model": "CENTRAL", **r} for r in grid]
    agg: Dict[tuple, dict] = {}
    for r in out["causes"]:                           # keep counts here; row-level detail stays in `cases`
        k = (r["regime"], r["cause"])
        a = agg.setdefault(k, {"regime": k[0], "cause": k[1], "rows": 0, "unseen_value": 0, "profile_in_train": 0,
                               "central_rule_matches": 0, "best_missed_rule_correct": 0, "best_support_eq1": 0})
        a["rows"] += 1
        for q in ("unseen_value", "profile_in_train", "central_rule_matches", "best_missed_rule_correct"):
            a[q] += int(r[q])
        a["best_support_eq1"] += int(r["best_support"] == 1)
    out["causes"] = [{**a, "n_test": len(test)} for a in agg.values()]
    return out


def ablation_cell(name: str, seed: int) -> dict:
    """Induction-side factors under RANDOM_PERM: feature cap, bins, local reduct, training size."""
    t = load(name)
    raw_tr, raw_te = outer_split(t, seed)
    out = []

    def run(label, train, test, cols, parts, local_cols=None, model="FEDERATED"):
        tgt = t.target
        local = {n: induce(train.iloc[p], (local_cols or {}).get(n, cols), tgt, 1.0, n) for n, p in parts.items()}
        rules = dedup([r for i in local.values() for r in i.rules])
        f = fit(rules, train.iloc[np.concatenate(list(parts.values()))], tgt)
        res = predict(f, f.matcher.counts(test))
        s = scores(test[tgt].astype(str).to_numpy(), res, f.default)
        why = {}
        if model == "FEDERATED" and local_cols is None:          # the oracle is defined on the common feature view
            rec, _ = diagnose_cell(train, test, cols, tgt, parts, local, f, res, np.zeros(len(test), dtype=bool))
            why = {f"cause_{c}_pct": 100 * sum(r["cause"] == c for r in rec) / len(test) for c in diagnose.ORDER}
            why["norule_profile_in_train_pct"] = 100 * sum(r["profile_in_train"] for r in rec) / len(test)
        out.append({"ablation": label, "model": model, "n_features": len(cols),
                    "train_rows": sum(map(len, parts.values())), **s, **rule_stats(f), **why})

    train, test, cols = discretise(t, raw_tr, raw_te)
    parts = partition.make("RANDOM_PERM", train, t.target, seed)
    run("BASE", train, test, cols, parts)
    if len(t.features) > C.FEATURE_CAP:
        a, b, c = discretise(t, raw_tr, raw_te, features=t.features[: C.FEATURE_CAP])
        run("FIRST6_FEATURES", a, b, c, parts)
        red = {n: list(select_minimum_reduct(a.iloc[p], c, t.target).selected_reduct) or c[:1] for n, p in parts.items()}
        run("FIRST6_REDUCT", a, b, c, parts, red)            # the historical federated protocol (6 features + reduct)
        out[-1]["n_features"] = float(np.mean([len(v) for v in red.values()]))
    if t.continuous:
        for bins in C.BIN_ABLATION:
            a, b, c = discretise(t, raw_tr, raw_te, bins=bins)
            run(f"BINS_{bins}", a, b, c, parts)
    if len(cols) <= C.REDUCT_MAX_FEATURES:
        red = {n: list(select_minimum_reduct(train.iloc[p], cols, t.target).selected_reduct) or cols[:1]
               for n, p in parts.items()}
        run("LOCAL_REDUCT", train, test, cols, parts, red)
        out[-1]["n_features"] = float(np.mean([len(v) for v in red.values()]))
    perm = np.random.default_rng([seed, 13]).permutation(len(train))
    for frac in C.LEARNING_FRACTIONS:
        run(f"CENTRAL_FRAC_{frac:.2f}", train, test, cols, {"Central": perm[: max(2, round(frac * len(train)))]},
            model="CENTRAL")
    return {"ablation": out}


def group_cell(name: str, seed: int) -> dict:
    """E5: what subject overlap between train/test and between clients does to the measured result."""
    t, out = load(name), []
    for proto, g_outer, kind in (("ROW_SPLIT+ROW_CLIENTS", False, "RANDOM_PERM"),
                                 ("SUBJECT_SPLIT+ROW_CLIENTS", True, "RANDOM_PERM"),
                                 ("SUBJECT_SPLIT+SUBJECT_CLIENTS", True, "GROUP")):
        raw_tr, raw_te = outer_split(t, seed, g_outer)
        train, test, cols = discretise(t, raw_tr, raw_te)
        parts = partition.make(kind, train, t.target, seed)
        a = partition.audit(parts, train, cols, t.target)
        _, _, _, f, res = baseline(train, test, cols, t.target, parts)
        leak = len(set(train["__subject__"]) & set(test["__subject__"]))
        out.append({"protocol": proto, "subjects_train_and_test": leak, **a, "sizes": "/".join(map(str, a["sizes"])),
                    **scores(test[t.target].astype(str).to_numpy(), res, f.default), **rule_stats(f)})
    return {"group": out}
