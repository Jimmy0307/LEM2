"""Exact DRSA / DOMLEM engine on compute primitives.

Approximations:
  * "strict"  - Strict Layer Reread: one blockwise dominance pass per union (comparison baseline);
                workspace = block x N booleans per pass.
  * "fused"   - Fused Exact: ONE tiled pass computing, per object x,
                min_dom(x) = min rank over D+(x) and max_dom(x) = max rank over D-(x); then for every t
                lower(Cl>=t) = min_dom >= t, upper(Cl>=t) = max_dom >= t,
                lower(Cl<=t) = max_dom <= t, upper(Cl<=t) = min_dom <= t.   Workspace = 2 x block x block.
Both are re-implemented here (legacy code is NOT imported) and must equal the paper reference
(`reference_baseline/drsa/domlem_paper_baseline.py`) and the independent NumPy oracle.

DOMLEM mirrors `find_rules` / `minimize_conditions` / `induce_certain_rules` of the paper reference line for line:
candidate order (criterion declaration order, ascending threshold from S), strict lexicographic (precision, hits)
improvement (first candidate kept on exact ties), S &= [best], weakening only to values occurring in B, per-union
non-redundancy.  Candidate counts are batched per criterion (`threshold_counts`, exact integers); precision is the
same Python int / int division as the reference.  No candidate reduction, no rule-count limits.
"""
from __future__ import annotations

from typing import Dict, List, Sequence

import numpy as np
import pandas as pd

from reference_baseline.drsa import adapter as A
from reference_baseline.drsa import domlem_paper_baseline as paper


class DrsaProblem:
    def __init__(self, frame: pd.DataFrame, spec: A.DrsaSpec, be):
        df = A.encode(frame, spec)                       # validates the spec (DefinitionRequired otherwise)
        self.df, self.spec, self.be = df, spec, be
        self.labels = list(df.index)
        self.n = len(df)
        self.names = spec.names
        self.dirs = spec.directions
        self.raw = {q: df[q].to_numpy(dtype=float) for q in self.names}
        self.draw = {q: be.asarray(self.raw[q]) for q in self.names}
        X = np.stack([self.raw[q] * (1.0 if self.dirs[q] == "gain" else -1.0) for q in self.names], axis=1)
        self.Xo = be.asarray(np.ascontiguousarray(X))
        self.rank = df[A.ENCODED].to_numpy(dtype=np.int32)
        self.drank = be.asarray(self.rank)

    # ------------------------------------------------------------------ helpers
    def mask(self, boolmask):
        return self.be.from_bool(self.be.asarray(np.asarray(boolmask, dtype=bool)))

    def labels_of(self, s) -> List:
        m = np.asarray(self.be.to_host(self.be.to_bool(s, self.n)))[: self.n]
        return [self.labels[i] for i in np.flatnonzero(m)]

    def cover_condition(self, c: paper.Condition):
        return self.be.compare_mask(self.draw[c.criterion], c.operator, c.threshold)

    def cover_complex(self, conds: Sequence[paper.Condition]):
        acc = self.be.full(self.n)
        for c in conds:
            acc = self.be.and_(acc, self.cover_condition(c))
        return acc


# ------------------------------------------------------------------------------------------ approximations
def approximation_masks(p: DrsaProblem, mode: str = "fused", block: int | None = None) -> Dict[str, dict]:
    n_cls = len(p.spec.class_order)
    be = p.be
    out = {}
    if mode == "fused":
        mn, mx = be.dominance_extrema(p.Xo, p.drank, block)
        mn, mx = np.asarray(be.to_host(mn)), np.asarray(be.to_host(mx))
        for t in range(2, n_cls + 1):
            out[f"upward>={t}"] = (p.rank >= t, mn >= t, mx >= t)
        for t in range(1, n_cls):
            out[f"downward<={t}"] = (p.rank <= t, mx <= t, mn <= t)
        return {k: {"union": u, "lower": lo, "upper": up} for k, (u, lo, up) in out.items()}
    if mode != "strict":
        raise ValueError(mode)
    for t in range(2, n_cls + 1):
        u = p.rank >= t
        lo, up = be.dominance_layer(p.Xo, p.mask(u), "upward", block)
        out[f"upward>={t}"] = {"union": u, "lower": _host(be, lo, p.n), "upper": _host(be, up, p.n)}
    for t in range(1, n_cls):
        u = p.rank <= t
        lo, up = be.dominance_layer(p.Xo, p.mask(u), "downward", block)
        out[f"downward<={t}"] = {"union": u, "lower": _host(be, lo, p.n), "upper": _host(be, up, p.n)}
    return out


def _host(be, s, n):
    return np.asarray(be.to_host(be.to_bool(s, n)))[:n].astype(bool)


def approximations(p: DrsaProblem, mode: str = "fused", block: int | None = None) -> Dict[str, Dict[str, List]]:
    """Same structure / sorted label lists as reference_baseline.drsa.adapter.approximations."""
    lab = np.asarray(p.labels, dtype=object)
    res = {}
    for k, d in approximation_masks(p, mode, block).items():
        u, lo, up = d["union"], d["lower"], d["upper"]
        res[k] = {"union": sorted(lab[u].tolist()), "lower": sorted(lab[lo].tolist()),
                  "upper": sorted(lab[up].tolist()), "boundary": sorted(lab[up & ~lo].tolist())}
    return res


def dominance_inconsistent(p: DrsaProblem, block: int | None = None) -> List:
    mn, mx = p.be.dominance_extrema(p.Xo, p.drank, block)
    mn, mx = np.asarray(p.be.to_host(mn)), np.asarray(p.be.to_host(mx))
    bad = (mx > p.rank) | (mn < p.rank)
    return sorted(np.asarray(p.labels, dtype=object)[bad].tolist())


# ------------------------------------------------------------------------------------------ DOMLEM
def _values_in(p: DrsaProblem, q: str, s) -> List[float]:
    m = _host(p.be, s, p.n)
    return sorted({float(v) for v in p.raw[q][m]})


def _minimize(p: DrsaProblem, E: List[paper.Condition], B) -> List[paper.Condition]:
    be = p.be
    E = list(E)

    def delete_pass(E):
        changed = True
        while changed and len(E) > 1:
            changed = False
            for i in range(len(E)):
                trial = E[:i] + E[i + 1:]
                if be.is_subset(p.cover_complex(trial), B):
                    E, changed = trial, True
                    break
        return E

    E = delete_pass(E)
    for i, cond in enumerate(list(E)):
        pos_values = _values_in(p, cond.criterion, B)
        if cond.operator == ">=":
            cands = sorted(v for v in pos_values if v <= cond.threshold)
        else:
            cands = sorted((v for v in pos_values if v >= cond.threshold), reverse=True)
        for thr in cands:
            tc = paper.Condition(cond.criterion, cond.operator, thr)
            trial = list(E)
            trial[i] = tc
            if be.is_subset(p.cover_complex(trial), B):
                E[i] = tc
                break
    return delete_pass(E)


def find_rules(p: DrsaProblem, B, sense: str, t: int, stats: dict) -> List[paper.Rule]:
    be = p.be
    G = B
    rules: List[paper.Rule] = []
    covers = []
    while be.any(G):
        E: List[paper.Condition] = []
        S = G
        cur = be.full(p.n)
        while not E or not be.is_subset(cur, B):
            best, best_score = None, None
            for q in p.names:
                op = paper.rule_operator(p.dirs[q], sense)
                thrs = _values_in(p, q, S)
                if not thrs:
                    continue
                total, hits = be.threshold_counts(p.draw[q], thrs, op, cur, G)
                total, hits = np.asarray(be.to_host(total)), np.asarray(be.to_host(hits))
                stats["candidate_evaluations"] += len(thrs)
                for j, thr in enumerate(thrs):
                    elem = paper.Condition(q, op, thr)
                    if elem in E:
                        continue
                    h, tot = int(hits[j]), int(total[j])
                    if h == 0:
                        continue
                    score = (h / tot, h)
                    if best_score is None or score > best_score:
                        best, best_score = elem, score
            if best is None:
                raise RuntimeError(f"DOMLEM could not find a candidate condition (sense={sense}, t={t})")
            E.append(best)
            S = be.and_(S, p.cover_condition(best))
            cur = p.cover_complex(E)
        E = _minimize(p, E, B)
        rc = p.cover_complex(E)
        if not be.is_subset(rc, B):
            raise AssertionError("induced certain rule is not pure")
        if not be.any(be.and_(rc, G)):
            raise AssertionError("rule does not reduce G")
        rules.append(paper.Rule(conditions=E, sense=sense, decision_threshold=t, cover=set(p.labels_of(rc))))
        covers.append(rc)
        union = be.empty(p.n)
        for c in covers:
            union = be.or_(union, c)
        G = be.andnot(B, union)
    i = 0
    while i < len(rules):
        other = be.empty(p.n)
        for j, c in enumerate(covers):
            if i != j:
                other = be.or_(other, c)
        if be.is_subset(B, other):
            rules.pop(i)
            covers.pop(i)
        else:
            i += 1
    return rules


def induce(p: DrsaProblem, mode: str = "fused", block: int | None = None, stats: dict | None = None):
    stats = stats if stats is not None else {}
    stats.setdefault("candidate_evaluations", 0)
    masks = approximation_masks(p, mode, block)
    classes = sorted(int(v) for v in np.unique(p.rank))
    rules: List[paper.Rule] = []
    for t in reversed(classes[1:]):
        lower = masks[f"upward>={t}"]["lower"] if f"upward>={t}" in masks else _missing(p, t, "upward", block)
        if lower.any():
            rules += find_rules(p, p.mask(lower), "upward", t, stats)
    for t in classes[:-1]:
        lower = masks[f"downward<={t}"]["lower"] if f"downward<={t}" in masks else _missing(p, t, "downward", block)
        if lower.any():
            rules += find_rules(p, p.mask(lower), "downward", t, stats)
    return rules


def _missing(p, t, sense, block):
    u = (p.rank >= t) if sense == "upward" else (p.rank <= t)
    lo, _ = p.be.dominance_layer(p.Xo, p.mask(u), sense, block)
    return _host(p.be, lo, p.n)


# ------------------------------------------------------------------------------------------ prediction
def predict_interval(be, frame: pd.DataFrame, rules: Sequence[paper.Rule], spec: A.DrsaSpec) -> pd.DataFrame:
    n_cls = len(spec.class_order)
    m = len(frame)
    vals = {q: be.asarray(frame[q].astype(float).to_numpy()) for q in spec.names}
    lower = np.ones(m, dtype=np.int64)
    upper = np.full(m, n_cls, dtype=np.int64)
    matched = np.zeros(m, dtype=bool)
    for r in rules:
        acc = be.full(m)
        for c in r.conditions:
            acc = be.and_(acc, be.compare_mask(vals[c.criterion], c.operator, c.threshold))
        hit = _host(be, acc, m)
        matched |= hit
        if r.sense == "upward":
            lower = np.where(hit, np.maximum(lower, int(r.decision_threshold)), lower)
        else:
            upper = np.where(hit, np.minimum(upper, int(r.decision_threshold)), upper)
    status = np.full(m, "INTERVAL", dtype=object)
    status[lower == upper] = "EXACT"
    status[lower > upper] = "CONFLICT"
    status[~matched] = "NO_RULE"
    return pd.DataFrame({"lower": lower, "upper": upper, "status": status}, index=frame.index)
