"""Targeted post-hoc checks for the academic review (11_ACADEMIC_REVIEW.md). Baseline models only; no new method.

Per (dataset, seed): rebuilds Centralized and Federated arm A, asserts that the stored scores are reproduced, then asks
  1. are errors on conflict rows caused by conflict?  -> same rows scored by Centralized, a random forest, majority class
  2. which model is better on rows BOTH answer?       -> removes the different-denominator problem of selective accuracy
  3. do globally false local rules drive the conflicts? -> composition of the matched rules
  4. are global counts obtainable from per-client counts? -> sum of client counts == pooled counts

  python -m experiments.closure_20261223.academic_audit --data docs/research/closure_20261223/data --workers 6
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import OneHotEncoder

from . import partition
from . import study as S
from .config import SEEDS
from .data import MAIN_PANEL, load
from .predict import ABSTAIN, Matcher

REGIMES = ("RANDOM_PERM", "DIRICHLET_0.5", "DIRICHLET_0.1")
TREES = 200


def pct(mask: np.ndarray) -> float:
    return 100 * float(mask.mean()) if len(mask) else float("nan")


def forest(train, test, cols, target, seed) -> np.ndarray:
    """Reference for how predictable the rows are from the same binned features (not a competitor of LEM2)."""
    enc = OneHotEncoder(handle_unknown="ignore").fit(train[cols].astype(str))
    rf = RandomForestClassifier(TREES, random_state=seed, n_jobs=1)
    rf.fit(enc.transform(train[cols].astype(str)), train[target].astype(str))
    return rf.predict(enc.transform(test[cols].astype(str))).astype(object)


def client_counts_match(rules, f, train, target, parts) -> bool:
    """The count-only round: each client reports two integers per rule."""
    matcher, n, s = Matcher(rules), 0, 0
    for p in parts.values():
        own = train.iloc[p]
        M = matcher.match(own)
        n = n + M.sum(axis=0)
        s = s + (M & (own[target].astype(str).to_numpy()[:, None] == matcher.decision[None, :])).sum(axis=0)
    return bool(np.array_equal(n, f.match_n) and np.array_equal(s, f.support_n))


def composition(f, M: np.ndarray, rows: np.ndarray) -> dict:
    """Do conflicts disappear when rules that are false on the pooled data (confidence < 1) are ignored?"""
    sure = f.confidence >= 1 - 1e-12
    A, dec = M[rows], f.matcher.decision
    n_dec = sum((A[:, sure & (dec == c)]).any(axis=1).astype(int) for c in set(dec.tolist()))
    return {"conf_has_false_rule_pct": pct(A[:, ~sure].any(axis=1)), "conf_left_two_sided_pct": pct(n_dec >= 2),
            "conf_left_one_sided_pct": pct(n_dec == 1), "conf_left_uncovered_pct": pct(n_dec == 0)}


def cell(job) -> list:
    name, seed, stored = job
    t = load(name)
    train, test, cols = S.discretise(t, *S.outer_split(t, seed))
    y = test[t.target].astype(str).to_numpy().astype(object)
    cen = S.baseline(train, test, cols, t.target, {"Central": np.arange(len(train))})[4]["pred"]
    counts = train[t.target].astype(str).value_counts()
    major = min(counts.index[counts == counts.max()])
    rf, rows = forest(train, test, cols, t.target, seed), []
    if abs(pct(cen == y) - stored["CENTRAL"]) > 1e-6:
        raise AssertionError(f"central not reproduced: {name} {seed}")
    for reg in REGIMES:
        parts = partition.make(reg, train, t.target, seed)
        _, rules, _, f, res = S.baseline(train, test, cols, t.target, parts)
        fed, conf = res["pred"], res["kind"] == "Conflict"
        if abs(pct(fed == y) - stored[reg]) > 1e-6:
            raise AssertionError(f"federated not reproduced: {name} {seed} {reg}")
        both, wrong = (fed != ABSTAIN) & (cen != ABSTAIN), conf & (fed != y)
        cen_m = np.where(cen == ABSTAIN, major, cen)
        r = {"dataset": name, "seed": seed, "regime": reg, "n_test": len(y), "n_conflict": int(conf.sum()),
             "counts_match": client_counts_match(rules, f, train, t.target, parts),
             "majority_pct": pct(y == major), "rf_pct": pct(rf == y), "fed_pct": pct(fed == y), "cen_pct": pct(cen == y),
             "fed_majority_pct": pct(np.where(fed == ABSTAIN, major, fed) == y), "cen_majority_pct": pct(cen_m == y),
             "both_answered_pct": pct(both), "both_fed_acc": pct((fed == y)[both]), "both_cen_acc": pct((cen == y)[both]),
             "cen_abstains_fed_acc": pct((fed == y)[(cen == ABSTAIN) & (fed != ABSTAIN)]),
             "err_conflict_pp": pct(wrong), "err_conflict_cen_right_pp": pct(wrong & (cen == y)),
             "err_conflict_cenmaj_wrong_pp": pct(wrong & (cen_m != y)), "err_conflict_rf_wrong_pp": pct(wrong & (rf != y)),
             "gain_conflict_cen_wrong_pp": pct(conf & (fed == y) & (cen_m != y))}
        for lab, mask in (("conf", conf), ("agree", ~conf & (fed != ABSTAIN)), ("norule", fed == ABSTAIN)):
            r.update({f"{lab}_fed_acc": pct((fed == y)[mask]), f"{lab}_cenmaj_acc": pct((cen_m == y)[mask]),
                      f"{lab}_rf_acc": pct((rf == y)[mask]), f"{lab}_majority_acc": pct((y == major)[mask])})
        rows.append({**r, **composition(f, res["M"], np.flatnonzero(conf))})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    m = pd.read_csv(Path(a.data) / "RAW_models.csv.gz")
    m = m[m.model.isin(["CENTRAL", "FEDERATED"])]
    m["k"] = np.where(m.model == "CENTRAL", "CENTRAL", m.regime)
    st = m.pivot_table(index=["dataset", "seed"], columns="k", values="correct_pct")
    jobs = [(d, s, st.loc[(d, s)].to_dict()) for d in MAIN_PANEL for s in SEEDS]
    with ProcessPoolExecutor(a.workers) as ex:
        df = pd.DataFrame([r for part in ex.map(cell, jobs, chunksize=4) for r in part])
    if not df.counts_match.all():
        raise AssertionError("client counts do not add up to the pooled counts")
    df.to_csv(Path(a.data) / "RAW_academic_audit.csv.gz", index=False, float_format="%.12g", lineterminator="\n",
              compression={"method": "gzip", "mtime": 0})
    print(len(df), "rows; stored scores reproduced; client counts equal pooled counts")


if __name__ == "__main__":
    main()
