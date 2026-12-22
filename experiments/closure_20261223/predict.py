"""Rule matching, case types, support-weighted voting, LERS partial matching and abstention-aware metrics.

Case types of a test row x with matched set R(x):
  NoRule    |R(x)| = 0
  Single    |R(x)| = 1
  Consensus |R(x)| >= 2, one decision
  Conflict  |R(x)| >= 2, two or more decisions
A Conflict row may additionally be a decision TIE (top vote not unique); a tie is not a NoRule. ABSTAIN is the
prediction of a NoRule row (scored wrong, advisor's rule); the legacy "default class" score is reported separately.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, Sequence

import numpy as np
import pandas as pd

from roughset.core import Rule

ABSTAIN = "__ABSTAIN__"
TYPES = ("NoRule", "Single", "Consensus", "Conflict")


class Matcher:
    """Counts satisfied conditions of every rule for every row (string equality, as in roughset.evaluation)."""

    def __init__(self, rules: Sequence[Rule]):
        self.rules = tuple(rules)
        pairs: Dict[tuple, int] = {}
        for r in self.rules:
            for a, v in r.conditions:
                pairs.setdefault((a, str(v)), len(pairs))
        self.pairs = pairs
        self.R = np.zeros((len(pairs), len(self.rules)), dtype=np.float32)
        for j, r in enumerate(self.rules):
            for a, v in r.conditions:
                self.R[pairs[(a, str(v))], j] = 1.0
        self.length = np.array([len(r.conditions) for r in self.rules], dtype=np.float32)
        self.decision = np.array([str(r.decision) for r in self.rules], dtype=object)

    def counts(self, frame: pd.DataFrame) -> np.ndarray:
        X = np.zeros((len(frame), len(self.pairs)), dtype=np.float32)
        cols = {a: frame[a].astype(str).to_numpy() for a, _ in self.pairs}
        for (a, v), i in self.pairs.items():
            X[:, i] = cols[a] == v
        return X @ self.R

    def match(self, frame: pd.DataFrame) -> np.ndarray:
        return self.counts(frame) == self.length


@dataclass
class Fitted:
    """A rule list with the pooled counts a server obtains from one count-only round with the clients."""
    matcher: Matcher
    match_n: np.ndarray      # sum over clients of |[T]_c|
    support_n: np.ndarray    # sum over clients of |[T]_c & class| = STANDARD_VOTING weight
    default: str

    @property
    def confidence(self) -> np.ndarray:
        return np.divide(self.support_n, self.match_n, out=np.zeros(len(self.match_n)), where=self.match_n > 0)


def fit(rules: Sequence[Rule], train: pd.DataFrame, target: str) -> Fitted:
    m = Matcher(rules)
    M, y = m.match(train), train[target].astype(str).to_numpy()
    counts = pd.Series(y).value_counts()
    default = min(counts.index[counts == counts.max()])
    same = y[:, None] == m.decision[None, :] if len(m.rules) else np.zeros_like(M)
    return Fitted(m, M.sum(axis=0).astype(float), (M & same).sum(axis=0).astype(float), default)


def case_types(M: np.ndarray, decision: np.ndarray) -> np.ndarray:
    n_match = M.sum(axis=1)
    n_dec = np.zeros(len(M), dtype=int)
    for d in set(decision.tolist()):
        n_dec += M[:, decision == d].any(axis=1)
    out = np.full(len(M), "NoRule", dtype=object)
    out[n_match == 1] = "Single"
    out[(n_match >= 2) & (n_dec == 1)] = "Consensus"
    out[n_dec >= 2] = "Conflict"
    return out


def vote(S: np.ndarray, present: np.ndarray, classes: np.ndarray, default: str):
    """argmax with the frozen tie rule (np.isclose; default class first, then smallest label). Returns (pred, tie)."""
    pred = np.full(len(S), ABSTAIN, dtype=object)
    tie = np.zeros(len(S), dtype=bool)
    hit = present.any(axis=1)
    if not hit.any():
        return pred, tie
    best = np.where(present, S, -np.inf).max(axis=1)
    ref = np.where(np.isfinite(best), best, 0.0)
    win = present & (np.abs(S - ref[:, None]) <= (1e-8 + 1e-5 * np.abs(ref))[:, None])
    out = classes[win.argmax(axis=1)]
    d = np.flatnonzero(classes == default)
    if len(d):
        out = np.where(win[:, d[0]], default, out)
    pred[hit] = out[hit]
    tie[hit] = win[hit].sum(axis=1) > 1
    return pred, tie


def _class_scores(W: np.ndarray, decision: np.ndarray, classes: np.ndarray):
    return np.column_stack([W[:, decision == c].sum(axis=1) for c in classes])


def predict(f: Fitted, counts: np.ndarray, keep: np.ndarray | None = None, partial: float | None = None) -> dict:
    """STANDARD_VOTING on complete matches; optional rule filter `keep`; optional LERS partial matching.

    partial = theta: a row WITHOUT any complete match is scored by sum over rules with matching factor
    mf = (satisfied conditions)/(conditions) >= theta, mf > 0, of mf * specificity * strength (Grzymala-Busse, LERS).
    """
    keep = np.ones(len(f.matcher.rules), dtype=bool) if keep is None else keep
    C, L = counts[:, keep], f.matcher.length[keep]
    dec, w = f.matcher.decision[keep], f.support_n[keep]
    M = C == L
    kind = case_types(M, dec)
    if not keep.any():
        z = np.zeros(len(C), dtype=bool)
        return {"pred": np.full(len(C), ABSTAIN, dtype=object), "kind": kind, "tie": z, "rescued": z, "M": M}
    classes = np.array(sorted(set(dec.tolist())), dtype=object)
    present = np.column_stack([M[:, dec == c].any(axis=1) for c in classes])
    pred, tie = vote(_class_scores(M * w, dec, classes), present, classes, f.default)
    rescued = np.zeros(len(C), dtype=bool)
    if partial is not None:
        rows = np.flatnonzero(kind == "NoRule")
        if len(rows):
            mf = C[rows] / L
            use = (mf >= partial - 1e-9) & (mf > 0)
            pres = np.column_stack([use[:, dec == c].any(axis=1) for c in classes])
            p2, t2 = vote(_class_scores(use * mf * L * w, dec, classes), pres, classes, f.default)
            pred[rows], tie[rows], rescued[rows] = p2, t2, p2 != ABSTAIN
    return {"pred": pred, "kind": kind, "tie": tie, "rescued": rescued, "M": M}


def scores(y: np.ndarray, r: dict, default: str) -> dict:
    """All rates in percent of the test set unless the name says otherwise."""
    y, pred, kind = np.asarray(y, dtype=object), r["pred"], r["kind"]
    n, answered, ok = len(y), pred != ABSTAIN, pred == y
    rec, f1 = [], []
    for c in sorted(set(y.tolist()) | set(pred[answered].tolist())):
        tp = int((ok & (y == c)).sum())
        nt, npred = int((y == c).sum()), int((pred == c).sum())
        if nt:
            rec.append(tp / nt)
        f1.append(2 * tp / (nt + npred))
    out = {f"{k.lower()}_pct": 100 * float((kind == k).mean()) for k in TYPES}
    conflict = kind == "Conflict"
    out.update(
        n_test=n,
        match_coverage_pct=100 * float((kind != "NoRule").mean()),
        answered_pct=100 * float(answered.mean()),
        effective_decision_coverage_pct=100 * float((answered & ~r["tie"]).mean()),
        tie_pct=100 * float(r["tie"].mean()),
        correct_pct=100 * float(ok.mean()),                       # "correctly covered"; NoRule counts as wrong
        correct_no_conflict_resolution_pct=100 * float((ok & answered & ~conflict).mean()),
        selective_acc_pct=100 * float(ok[answered].mean()) if answered.any() else float("nan"),
        conflict_acc_pct=100 * float(ok[conflict].mean()) if conflict.any() else float("nan"),
        rescued_pct=100 * float(r["rescued"].mean()),
        rescued_acc_pct=100 * float(ok[r["rescued"]].mean()) if r["rescued"].any() else float("nan"),
        legacy_default_acc_pct=100 * float(np.where(answered, ok, y == default).mean()),
        balanced_acc_pct=100 * float(np.mean(rec)), macro_f1_pct=100 * float(np.mean(f1)),
    )
    return out


def rule_stats(f: Fitted, keep: np.ndarray | None = None) -> dict:
    keep = np.ones(len(f.matcher.rules), dtype=bool) if keep is None else keep
    k = int(keep.sum())
    size = [len(json.dumps([list(map(str, c)) for c in r.conditions] + [str(r.decision)]).encode())
            for r, u in zip(f.matcher.rules, keep) if u]
    mean = lambda a: float(a[keep].mean()) if k else float("nan")
    return {"rules": k, "rule_len": mean(f.matcher.length), "rule_support": mean(f.support_n),
            "rule_conf_global": mean(f.confidence),
            "rules_conf_lt1_pct": 100 * float((f.confidence[keep] < 1 - 1e-12).mean()) if k else float("nan"),
            "rule_bytes": int(sum(size))}
