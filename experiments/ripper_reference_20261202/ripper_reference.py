"""RIPPER reference check (2026-12-02): project RIPPER-style v2 vs wittgenstein RIPPERk on identical inputs.

Scope: ONLY the existing RIPPER pilot (Iris, Wine first 6, Breast Cancer first 6; seeds 38-47; split 64_16_20;
EQUAL_WIDTH_3; ALL_FEATURES; scenarios CENTRALIZED / FED_IID / FED_A05 / FED_A01), inputs rebuilt with the pilot's
own `federated_decision_making.layer2.prepare` and checked against the stored pilot rule records.

Implementations (never conflated):
  * OURS  = layer2_ripper_corrected v2 "RIPPER-style" (project implementation; NOT JRip, NOT Cohen-exact).
  * WITT  = wittgenstein 0.3.4 RIPPER (k=2 optimisation rounds) = binary RIPPERk; multi-class handled HERE by Cohen's
            ordered one-vs-rest: classes by ascending training frequency (ties by name), learn class c against all
            remaining rows, remove the rows its rules cover, default = last (most frequent) class.
  * Weka JRip and Cohen's original C implementation: NOT RUN (no Java / Weka / original code on this machine).
Federated (both implementations): each client learns locally; rules are UNIONed (equality conditions) and resolved
by the six project policies with the NATIVE default (client native defaults weighted by client rows) - a
FEDERATED EXTENSION, not standard RIPPER. Centralized native semantics = ordered decision list + default.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import wittgenstein as lw

from federated_decision_making.layer2 import _settings, prepare
from federated_decision_making.layer2_ripper_corrected import fit_corrected
from federated_decision_making.runner import Case
from fedrs.predict import POLICIES, build_context, candidate_profile, match_matrix, resolve_scalable, variant_matrix
from roughset.core import Rule

PILOT = Path("/home/user/lem2_runs/layer2_ripper_default_20261130_final")
DATASETS = ("iris", "wine_first6", "breast_cancer_first6")
SEEDS = tuple(range(38, 48))
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")


def class_order(labels: pd.Series):
    c = labels.astype(str).value_counts()
    return sorted(c.index, key=lambda k: (c[k], k))          # ascending frequency, ties by name (= OURS)


def fit_witt(frame, attrs, target, seed):
    """Cohen-style ordered one-vs-rest with wittgenstein binary RIPPERk. Returns ordered [(conds, cls)], default."""
    df = frame[list(attrs) + [target]].copy()
    df[target] = df[target].astype(str)
    order = class_order(df[target])
    default = order[-1]
    rules, remaining, events = [], df, []
    for cls in order[:-1]:
        if remaining.empty or not (remaining[target] == cls).any():
            events.append((cls, "NO_POSITIVES"))
            continue
        if (remaining[target] == cls).all():
            events.append((cls, "NO_NEGATIVES"))
            continue
        clf = lw.RIPPER(k=2, random_state=seed)
        clf.fit(remaining, class_feat=target, pos_class=cls)
        learned = [tuple((c.feature, str(c.val)) for c in r.conds) for r in clf.ruleset_.rules if r.conds]
        rules += [(t, cls) for t in learned]
        events.append((cls, f"{len(learned)}_RULES"))
        if learned:
            covered = clf.ruleset_.covers(remaining)
            remaining = remaining.drop(index=covered.index)
    return rules, default, {"class_order": order, "events": events}


def ordered_predict(rules, default, frame):
    pred = np.full(len(frame), default, dtype=object)
    undecided = np.ones(len(frame), dtype=bool)
    for terms, cls in rules:
        hit = undecided.copy()
        for a, v in terms:
            hit &= frame[a].astype(str).to_numpy() == str(v)
        pred[hit] = cls
        undecided &= ~hit
    return pred, undecided


def native_default(per_client_defaults, clients, target):
    votes, pooled = Counter(), Counter()
    for name, df in clients.items():
        votes[per_client_defaults[name]] += len(df)
        pooled.update(df[target].astype(str).value_counts().to_dict())
    return max(votes, key=lambda c: (votes[c], pooled[c], c))


def evaluate(impl, local, defaults, clients, test, target):
    """Federated extension: UNION + six policies with native default; plus centralized native ordered list."""
    union, seen = [], set()
    for name, rules in local.items():
        for terms, cls in rules:
            r = Rule(tuple(terms), cls, name)
            if r.key not in seen:
                seen.add(r.key)
                union.append(r)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    y = test[target].astype(str).to_numpy()
    out = {"impl": impl, "rule_count": len(union),
           "mean_rule_length": float(np.mean([len(r.conditions) for r in union])) if union else 0.0,
           "zero_rule_clients": sum(1 for v in local.values() if not v),
           "default_class": native_default(defaults, clients, target)}
    if union:
        ctx = build_context(tuple(union), pooled, target, out["default_class"])
        mv = variant_matrix(match_matrix(test, tuple(union)), ctx, "A_ALL_RULES")
        prof = candidate_profile(mv, ctx, y)
        out["coverage_pct"] = 100 * float((~prof["no_hit"]).mean())
        out["conflict_pct"] = 100 * float(prof["multi"].mean())
        for p in POLICIES:
            out[f"acc_{p}"] = 100 * float((resolve_scalable(mv, ctx, p).astype(str) == y).mean())
    else:
        out.update(coverage_pct=0.0, conflict_pct=0.0, **{f"acc_{p}": 100 * float((y == out["default_class"]).mean()) for p in POLICIES})
    if len(local) == 1:
        (name, rules), = local.items()
        pred, und = ordered_predict(rules, defaults[name], test)
        out["acc_native_ordered"] = 100 * float((pred.astype(str) == y).mean())
        out["native_default_share_pct"] = 100 * float(und.mean())
        out["_native_pred"] = pred.astype(str)
    return out


_INDEX = None


def stored_rules(dataset, seed, scenario):
    """Rule set of the stored pilot record (ripper_corrected, ALL_FEATURES, NATIVE_RIPPER_DEFAULT arm)."""
    global _INDEX
    if _INDEX is None:
        _INDEX = {}
        for f in (PILOT / "results").glob("*.json"):
            rec = json.loads(f.read_text())
            if "case" not in rec or rec.get("status") != "SUCCESS":
                continue                                    # summaries / manifests, not model records
            c = rec["case"]
            if (rec["algorithm"], rec["feature_mode"], c["options"].get("default_class")) == (
                    "ripper_corrected", "ALL_FEATURES", "NATIVE_RIPPER_DEFAULT"):
                _INDEX[(c["dataset_id"], c["seed"], c["scenario"])] = {
                    (tuple(sorted(tuple(t) for t in r["conditions"])), r["decision"]) for r in rec["model_diagnostics"]["rules"]}
    return _INDEX.get((dataset, seed, scenario))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, rule_rows, parity = [], [], []
    for ds in DATASETS:
        csv = PILOT / "datasets" / f"{ds}.csv"
        raw = pd.read_csv(csv)
        feats = [c for c in raw.columns if c != "target"]
        for seed in SEEDS:
            for sc in SCENARIOS:
                case = Case(dataset_id=ds, csv=str(csv), target="target", features=tuple(feats), algorithm="ripper_corrected",
                            scenario=sc, seed=seed, split="64_16_20", options={"feature_mode": "ALL_FEATURES", "bins": 3, "continuous": feats})
                tables, clients, attrs, *_ = prepare(case, raw, _settings(case))
                local = {}
                for impl in ("OURS", "WITT"):
                    loc, dflt, meta = {}, {}, {}
                    for name, frame in clients.items():
                        if impl == "OURS":
                            r, m = fit_corrected(frame, attrs, "target", seed)
                            loc[name], dflt[name] = [(tuple(t), c) for t, c in r], m["native_default"]
                            meta[name] = {"class_order": m["class_order"]}
                        else:
                            loc[name], dflt[name], meta[name] = fit_witt(frame, attrs, "target", seed)
                    local[impl] = loc
                    res = evaluate(impl, loc, dflt, clients, tables["test"], "target")
                    res.update(dataset=ds, seed=seed, scenario=sc, test_rows=len(tables["test"]),
                               class_orders=json.dumps({k: v["class_order"] for k, v in meta.items()}),
                               client_defaults=json.dumps(dflt))
                    rows.append(res)
                    for name, rules in loc.items():
                        for t, c in rules:
                            rule_rows.append({"impl": impl, "dataset": ds, "seed": seed, "scenario": sc, "client": name,
                                              "decision": c, "conditions": json.dumps(t), "length": len(t)})
                # compare by rule key (sorted conditions, decision) = fedrs UNION semantics
                ours = {(tuple(sorted(t)), c) for rules in local["OURS"].values() for t, c in rules}
                witt = {(tuple(sorted(t)), c) for rules in local["WITT"].values() for t, c in rules}
                st = stored_rules(ds, seed, sc)
                parity.append({"dataset": ds, "seed": seed, "scenario": sc,
                               "ours_equals_stored_pilot": None if st is None else ours == st,
                               "rule_jaccard_ours_witt": len(ours & witt) / len(ours | witt) if ours | witt else 1.0})
                if sc == "CENTRALIZED":
                    o = next(r for r in rows if r["impl"] == "OURS" and (r["dataset"], r["seed"], r["scenario"]) == (ds, seed, sc))
                    w = next(r for r in rows if r["impl"] == "WITT" and (r["dataset"], r["seed"], r["scenario"]) == (ds, seed, sc))
                    parity[-1]["native_prediction_agreement_pct"] = 100 * float((o["_native_pred"] == w["_native_pred"]).mean())
                print(ds, seed, sc, flush=True)
    df = pd.DataFrame([{k: v for k, v in r.items() if k != "_native_pred"} for r in rows])
    df.to_csv(out / "RIPPER_REFERENCE_PER_MODEL.csv", index=False)
    pd.DataFrame(rule_rows).to_csv(out / "RIPPER_REFERENCE_RULES.csv", index=False)
    pd.DataFrame(parity).to_csv(out / "RIPPER_REFERENCE_PARITY.csv", index=False)
    num = [c for c in df.columns if c.startswith("acc_") or c in ("rule_count", "mean_rule_length", "coverage_pct", "conflict_pct",
                                                                    "zero_rule_clients", "native_default_share_pct")]
    summ = df.groupby(["impl", "scenario", "dataset"])[num].mean().groupby(["impl", "scenario"]).mean()   # seeds first, then datasets
    summ.round(3).to_csv(out / "RIPPER_REFERENCE_SUMMARY.csv")
    print(summ.round(2).to_string())
    print(pd.DataFrame(parity).drop(columns=["dataset", "seed"]).groupby("scenario").mean(numeric_only=True).round(3).to_string())
    print("ours==stored pilot:", pd.DataFrame(parity).ours_equals_stored_pilot.value_counts(dropna=False).to_dict())


if __name__ == "__main__":
    main()
