"""Assemble Phase 3 checkpoints into the Task 9 CSVs (works identically on smoke and remote outputs).

usage: python -m phase3.assemble RUN_DIR OUT_DIR [--hist /home/user/lem2_runs]
Outputs: FEATURE_SCALING_RESULTS.csv, REDUCT_ABLATION_RESULTS.csv, PAIRED_PREDICTION_TRANSITIONS.csv,
CONFLICT_ACCURACY_DECOMPOSITION.csv, RULE_QUALITY_DIAGNOSTICS.csv, POLICY_SELECTION_COMPARISON.csv,
EXACT_PARITY_RESULTS.csv, HISTORICAL_PARITY.csv (only when --hist is given and the F6 cohort is equivalent).
"""
from __future__ import annotations

import csv
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

from fedrs.predict import POLICIES

from .evidence import aggregate_candidate_recall, aggregate_decomposition, candidate_recall, decomposition, rule_quality, transitions
from .loader import frozen_meta

PAIRS = (("C1", "F2"), ("C0", "F0"), ("C1", "F1"), ("F1", "F2"), ("C0", "C1"), ("F0", "F2"), ("C1G", "F2G"))
POLICY_ORDER = ("SIMPLE_VOTING", "GLOBAL_STRENGTH", "STANDARD_VOTING", "FIRST_MATCH", "POPULATION_STANDARD",
                "POPULATION_GLOBAL")
HIST = {"80_20": ("protocol_compare_20261128", "HOLDOUT_80_20"), "64_16_20": ("protocol_compare_20261128", "NESTED_64_16_20"),
        "60_20_20": ("protocol_602020_20261130", "NESTED_60_20_20")}


def checkpoints(run):
    for p in sorted(glob.glob(f"{run}/checkpoints/*/*.json")):
        rec = json.loads(Path(p).read_text())
        if rec.get("complete"):
            yield Path(p), rec


def key(rec):
    return {k: rec[k] for k in ("dataset", "seed", "protocol", "ordering", "budget", "k", "budget_status")}


def load_ev(path, ctl, split):
    ent = ctl.get("evidence_files", {}).get(split)
    if not ent:
        return None
    df = pd.read_parquet(path.parent / ent["file"])
    return {c: df[c].to_numpy() for c in df.columns}


def select_policy(rows, variant, metric="accuracy_pct"):
    """Validation-best policy; accuracy is primary (closure contract), balanced accuracy is the sensitivity metric."""
    val = {r["selection_policy"]: r[metric] for r in rows if r["split"] == "val" and r["rule_variant"] == variant}
    if not val:
        return None
    best = max(val.values())
    return next(p for p in POLICY_ORDER if p in val and val[p] == best)


def stopped(run):
    """Datasets whose line was stopped by an exact-parity failure (runner STOP markers): excluded from every table."""
    return {json.loads(p.read_text())["dataset"]: json.loads(p.read_text())["reason"]
            for p in sorted(Path(run).glob("STOP/*.json"))}


def main(run, out, hist=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stop = stopped(run)
    write(out / "STOPPED_DATASETS.csv", [{"dataset": d, "reason": r} for d, r in stop.items()] or
          [{"dataset": "", "reason": "NONE (no dataset line stopped)"}])
    res, red, trans, dec, rq, par, sel = [], [], [], [], [], [], []
    val_sel = {}                     # (dataset, seed, ordering, budget, control, variant) -> policy chosen on 64_16_20 val
    recs = [(p, r) for p, r in checkpoints(run) if r["dataset"] not in stop]
    for path, rec in recs:
        if rec["protocol"] == "64_16_20":
            for c, ctl in rec.get("controls", {}).items():
                for v in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
                    if ctl.get("rows"):
                        for m in ("accuracy_pct", "balanced_accuracy_pct"):
                            val_sel[(rec["dataset"], rec["seed"], rec["ordering"], rec["budget"], c, v, m)] = \
                                select_policy(ctl["rows"], v, m)
    for path, rec in recs:
        k = key(rec)
        if rec["budget_status"] != "APPLICABLE":
            res.append({**k, "control": "", "status": rec["budget_status"]})
            continue
        for name, chk in rec.get("parity", {}).items():
            par.append({**k, "pair": name, **{a: b for a, b in chk.items()}})
        evs = {}
        for c, ctl in rec["controls"].items():
            if not ctl.get("rows"):
                res.append({**k, "control": c, "status": ctl["status"]})
                red.append({**k, "control": c, "status": ctl["status"]})
                continue
            for r in ctl["rows"]:
                res.append({**k, "control": c, "status": "OK", "n_features": len(rec["budget_features"]),
                            "n_continuous": len(rec["continuous"]), **r})
            m = ctl["meta"]
            stv = [r for r in ctl["rows"] if r["split"] == "test" and r["rule_variant"] == "A_ALL_RULES"
                   and r["selection_policy"] == "STANDARD_VOTING"][0]
            sizes = [v["size"] for v in ctl["reducts"].values()]
            red.append({**k, "control": c, "status": "OK", "system": m["system"], "reduct_mode": m["reduct"],
                        "n_features": len(rec["budget_features"]), "global_reduct": json.dumps(ctl.get("global_reduct")),
                        "client_reducts": json.dumps({a: b["reduct"] for a, b in ctl["reducts"].items()}),
                        "reduct_size_mean": sum(sizes) / len(sizes), "reduct_size_max": max(sizes),
                        "reduct_candidates": json.dumps({a: b["candidates"] for a, b in ctl["reducts"].items()}),
                        "local_pos_full_mean": sum(v["pos_full"] for v in ctl["reducts"].values()) / len(sizes),
                        "local_pos_reduct_mean": sum(v["pos_reduct"] for v in ctl["reducts"].values()) / len(sizes),
                        "global_pos_budget": m["global_pos_fraction_budget"], "rule_count": m["rule_count"],
                        "default_class": m["default_class"], "test_accuracy_stv_A": stv["accuracy_pct"],
                        "test_coverage_A": stv["coverage_pct"], "test_conflict_A": stv["conflict_rate_pct"],
                        "seconds": ctl["seconds"]})
            rq.append({**k, "control": c, **rule_quality(ctl["rules"])})
            ev = load_ev(path, ctl, "test")
            if ev is not None:
                evs[c] = ev
            for v in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
                r0 = next(r for r in ctl["rows"] if r["split"] == "test" and r["rule_variant"] == v)
                rq[-1].update({f"{v}__{a}": b for a, b in (candidate_recall(ev, v) if ev is not None
                                                           else aggregate_candidate_recall(r0)).items()})
            for v in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
                test = {r["selection_policy"]: r for r in ctl["rows"] if r["split"] == "test" and r["rule_variant"] == v}
                pick = {}
                for m in ("accuracy_pct", "balanced_accuracy_pct"):
                    pick[m] = select_policy(ctl["rows"], v, m) if rec["protocol"] != "80_20" else val_sel.get(
                        (rec["dataset"], rec["seed"], rec["ordering"], rec["budget"], c, v, m))
                chosen, chosen_ba = pick["accuracy_pct"], pick["balanced_accuracy_pct"]
                sel.append({**k, "control": c, "rule_variant": v, "selected_policy": chosen,
                            "selection_metric": "validation accuracy (primary)",
                            "selection_source": "own validation" if rec["protocol"] != "80_20" else "64_16_20 validation",
                            "test_acc_selected": test[chosen]["accuracy_pct"] if chosen else None,
                            "test_ba_selected": test[chosen]["balanced_accuracy_pct"] if chosen else None,
                            "selected_policy_by_val_ba": chosen_ba,
                            "test_acc_selected_by_val_ba": test[chosen_ba]["accuracy_pct"] if chosen_ba else None,
                            "test_ba_selected_by_val_ba": test[chosen_ba]["balanced_accuracy_pct"] if chosen_ba else None,
                            "test_acc_stv": test["STANDARD_VOTING"]["accuracy_pct"],
                            "test_ba_stv": test["STANDARD_VOTING"]["balanced_accuracy_pct"],
                            "test_acc_policy_spread": max(t["accuracy_pct"] for t in test.values()) - min(t["accuracy_pct"] for t in test.values())})
        for a, b in PAIRS:
            ca, cb = rec["controls"].get(a, {}), rec["controls"].get(b, {})
            if not (ca.get("rows") and cb.get("rows")):
                continue
            ta = {(r["rule_variant"], r["selection_policy"]): r for r in ca["rows"] if r["split"] == "test"}
            tb = {(r["rule_variant"], r["selection_policy"]): r for r in cb["rows"] if r["split"] == "test"}
            for v in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
                for p in POLICIES:
                    base = {**k, "arm_a": a, "arm_b": b, "rule_variant": v, "policy": p}
                    agg = aggregate_decomposition(ta[(v, p)], tb[(v, p)])
                    row = {**base, "source": "AGGREGATE_COUNTS", **agg}
                    if a in evs and b in evs:      # acceptance / smoke: prove aggregate == row-level, add joint table
                        rl = decomposition(evs[a], evs[b], v, p)
                        row["row_level_max_abs_diff"] = max(abs(rl[c] - agg[c]) for c in agg if c != "n"
                                                            and not (rl[c] != rl[c] and agg[c] != agg[c]))
                        row.update({c: x for c, x in rl.items() if c.startswith("joint_")})
                        trans.append({**base, **transitions(evs[a], evs[b], v, p)})
                    dec.append(row)
    if not trans:
        trans = [{"status": "NOT_AVAILABLE: no per-row evidence in this stage (Amendment A4). Paired row "
                            "transitions (A-only / B-only correct) cannot be derived from aggregate counts."}]
    for name, rows in (("FEATURE_SCALING_RESULTS", res), ("REDUCT_ABLATION_RESULTS", red),
                       ("PAIRED_PREDICTION_TRANSITIONS", trans), ("CONFLICT_ACCURACY_DECOMPOSITION", dec),
                       ("RULE_QUALITY_DIAGNOSTICS", rq), ("POLICY_SELECTION_COMPARISON", sel),
                       ("EXACT_PARITY_RESULTS", par)):
        write(out / f"{name}.csv", rows)
    if hist:
        write(out / "HISTORICAL_PARITY.csv", historical_parity(recs, hist))


def _ref_rows(hist_root, rec, control, label, run):
    """Historical rows from the run directory, or from the shipped HISTORICAL_REFERENCE_PILOT.csv.gz (remote)."""
    if str(hist_root).endswith(".csv.gz"):
        if not hasattr(_ref_rows, "cache"):
            _ref_rows.cache = pd.read_csv(hist_root, float_precision="round_trip")
        df = _ref_rows.cache
        sub = df[(df.dataset == rec["dataset"]) & (df.seed == rec["seed"]) & (df.protocol == rec["protocol"])
                 & (df.control == control)]
        return {(r["split"], r["rule_variant"], r["selection_policy"]): r for r in sub.to_dict("records")}
    scen = {"C1": "CENTRALIZED", "F2": "FED_IID"}[control]
    f = Path(hist_root) / run / "checkpoints" / rec["dataset"].replace(":", "__", 1) / f"seed{rec['seed']:02d}__{scen}.json"
    if not f.exists():
        return {}
    return {(r.get("split", "test"), r["rule_variant"], r["selection_policy"]): r
            for r in json.loads(f.read_text())["rows"] if (r.get("protocol") or r.get("split_mode")) == label}


def historical_parity(recs, hist_root):
    """C1/F2 on exactly the frozen feature list (SOURCE ordering) vs historical V1 rows, exact equality."""
    out = []
    fields = ("accuracy_pct", "balanced_accuracy_pct", "conflict_rate_pct", "candidate_coverage_pct", "no_match_count", "rule_count")
    for path, rec in recs:
        if rec["ordering"] != "SOURCE" or rec["budget_status"] != "APPLICABLE":
            continue
        if list(rec["budget_features"]) != list(frozen_meta(rec["dataset"])["features"]):
            continue
        run, label = HIST[rec["protocol"]]
        for c in ("C1", "F2"):
            ctl = rec["controls"].get(c, {})
            hrows = _ref_rows(hist_root, rec, c, label, run)
            if not hrows or not ctl.get("rows"):
                continue
            mism = 0
            n = 0
            for r in ctl["rows"]:
                h = hrows.get((r["split"], r["rule_variant"], r["selection_policy"]))
                if h is None:
                    continue
                n += 1
                mism += any(r[x] != h[x] for x in fields if x in h)
            out.append({"dataset": rec["dataset"], "seed": rec["seed"], "protocol": rec["protocol"], "control": c,
                        "historical_run": run, "historical_label": label, "rows_compared": n, "rows_mismatched": mism,
                        "status": "EXACT_MATCH" if n and not mism else ("NO_ROWS" if not n else "MISMATCH")})
    return out


def write(path, rows):
    if not rows:
        rows = [{"status": "NO_ROWS"}]
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[1], a[a.index("--hist") + 1] if "--hist" in a else None)
