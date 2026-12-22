"""Post-hoc audit of partial matching (requested by the code review; 01_RESEARCH_DESIGN.md section 9).

conflict_pct counts complete matches only, so a row rescued by partial matching stays "NoRule" even when the partially
matched rules disagree. This script rebuilds the arms with their stored settings, asserts that the stored scores are
reproduced, and adds (1) conflict including partial matches, (2) the control "arm A + majority class for NoRule".

  python -m experiments.closure_20261223.partial_audit --data docs/research/closure_20261223/data --workers 4
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import partition
from . import study as S
from .config import SEEDS
from .data import MAIN_PANEL, load
from .predict import fit, predict, scores

ARMS = ("A_BASELINE", "C2_PARTIAL_MATCH", "E1_MAX_CORRECT", "E2_LOW_CONFLICT")


def partial_conflict(f, counts: np.ndarray, keep: np.ndarray, theta, rescued: np.ndarray) -> np.ndarray:
    """Rescued rows whose partially matching rules carry at least two decisions."""
    out = np.zeros(len(counts), dtype=bool)
    if theta is None or not rescued.any():
        return out
    mf = counts[:, keep] / f.matcher.length[keep]
    use = (mf >= theta - 1e-9) & (mf > 0)
    dec = f.matcher.decision[keep]
    return rescued & (sum(use[:, dec == c].any(axis=1).astype(int) for c in set(dec.tolist())) >= 2)


def cell(job) -> list:
    name, seed, stored = job
    t = load(name)
    train, test, cols = S.discretise(t, *S.outer_split(t, seed))
    y, rows = test[t.target].astype(str).to_numpy(), []
    for (model, regime), group in pd.DataFrame(stored).groupby(["model", "regime"]):
        parts = {"Central": np.arange(len(train))} if model == "CENTRAL" else partition.make(regime, train, t.target, seed)
        need = tuple(sorted({"LEM2", *group["variant"]}))
        rules = S.merge([S.local_variants(train.iloc[p], cols, t.target, seed, n, need)[0] for n, p in parts.items()])
        for v, g in group.groupby("variant"):
            f = fit(rules[v], train, t.target)
            counts = f.matcher.counts(test)
            for r in g.to_dict("records"):
                conf = None if pd.isna(r["conf_global"]) else r["conf_global"]
                theta = None if pd.isna(r["partial"]) else r["partial"]
                keep = np.ones(len(rules[v]), dtype=bool) if conf is None else f.confidence >= conf - 1e-12
                p = predict(f, counts, keep, theta)
                s = scores(y, p, f.default)
                if abs(s["correct_pct"] - r["correct_pct"]) > 1e-6 or abs(s["conflict_pct"] - r["conflict_pct"]) > 1e-6:
                    raise AssertionError(f"stored result not reproduced: {name} {seed} {model} {regime} {r['arm']}")
                pc = partial_conflict(f, counts, keep, theta, p["rescued"])
                base = {"dataset": name, "seed": seed, "model": model, "regime": regime}
                rows.append({**base, "arm": r["arm"], **{k: s[k] for k in ("correct_pct", "balanced_acc_pct", "macro_f1_pct",
                             "conflict_pct", "rescued_pct")}, "partial_conflict_pct": 100 * pc.mean(),
                             "conflict_incl_partial_pct": s["conflict_pct"] + 100 * pc.mean()})
                if r["arm"] == "A_BASELINE":
                    d = {**p, "pred": np.where(p["kind"] == "NoRule", f.default, p["pred"])}
                    s = scores(y, d, f.default)
                    rows.append({**base, "arm": "A_PLUS_MAJORITY", **{k: s[k] for k in ("correct_pct", "balanced_acc_pct",
                                 "macro_f1_pct", "conflict_pct", "rescued_pct")}, "partial_conflict_pct": 0.0,
                                 "conflict_incl_partial_pct": s["conflict_pct"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    st = pd.read_csv(Path(a.data) / "RAW_strategies.csv.gz")
    st = st[st.arm.isin(ARMS)][["dataset", "seed", "model", "regime", "arm", "variant", "conf_global", "partial",
                                "correct_pct", "conflict_pct"]]
    jobs = [(d, s, st[(st.dataset == d) & (st.seed == s)].to_dict("records")) for d in MAIN_PANEL for s in SEEDS]
    with ProcessPoolExecutor(a.workers) as ex:
        rows = [r for part in ex.map(cell, jobs, chunksize=6) for r in part]
    df = pd.DataFrame(rows).sort_values(["dataset", "seed", "model", "regime", "arm"])
    df.to_csv(Path(a.data) / "RAW_partial_audit.csv.gz", index=False, float_format="%.12g", lineterminator="\n",
              compression={"method": "gzip", "mtime": 0})
    print(len(df), "rows; all stored scores reproduced")


if __name__ == "__main__":
    main()
