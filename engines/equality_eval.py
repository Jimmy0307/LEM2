"""Equality-rule evaluation on a compute backend (boolean matching + integer support counting).

The backend produces the (rows x rules) match matrix and the (rules x train-rows) support matrix with the exact
string-equality semantics of `fedrs.predict.match_matrix` / `build_context` (``frame[a].astype(str) == str(v)``).
All resolution logic (variants, six policies, ties, metrics) is the frozen fedrs host code.
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

from fedrs.predict import RuleContext


def _encode(frames: Sequence[pd.DataFrame], rules) -> Tuple[List[str], Dict[str, Dict[str, int]], List[np.ndarray]]:
    """Shared string vocabulary per attribute; returns per-frame int32 code matrices (one column per attribute)."""
    attrs = sorted({a for r in rules for a, _ in r.conditions})
    vocab: Dict[str, Dict[str, int]] = {}
    for a in attrs:
        seen: Dict[str, int] = {}
        for f in frames:
            for s in f[a].astype(str).to_numpy():
                if s not in seen:
                    seen[s] = len(seen)
        for r in rules:
            for b, v in r.conditions:
                if b == a and str(v) not in seen:
                    seen[str(v)] = len(seen)
        vocab[a] = seen
    mats = []
    for f in frames:
        cols = [np.fromiter((vocab[a][s] for s in f[a].astype(str).to_numpy()), dtype=np.int32, count=len(f))
                for a in attrs]
        mats.append(np.stack(cols, axis=1) if cols else np.zeros((len(f), 0), dtype=np.int32))
    return attrs, vocab, mats


def _rule_codes(rules, attrs, vocab):
    col = {a: i for i, a in enumerate(attrs)}
    return [[(col[a], vocab[a][str(v)]) for a, v in r.conditions] for r in rules]


def match_matrix(be, frame: pd.DataFrame, rules) -> np.ndarray:
    """(n_rows, n_rules) bool, identical to fedrs.predict.match_matrix."""
    rules = tuple(rules)
    attrs, vocab, (codes,) = _encode([frame], rules)
    stack = be.equality_match(be.asarray(codes), _rule_codes(rules, attrs, vocab))
    if len(rules) == 0:
        return np.ones((len(frame), 0), dtype=bool)
    return np.ascontiguousarray(be.to_host(be.to_bool(stack, len(frame))).T)


def build_context(be, rules, pooled_train: pd.DataFrame, target: str, default_class: str) -> RuleContext:
    """fedrs.predict.build_context with support / weights computed by the backend (integer popcounts)."""
    rules = tuple(rules)
    decisions = np.asarray([str(r.decision) for r in rules], dtype=object)
    classes = tuple(sorted(set(decisions.tolist()), key=str))
    lookup = {c: i for i, c in enumerate(classes)}
    rule_class = np.asarray([lookup[d] for d in decisions], dtype=int)
    y = pooled_train[target].astype(str).to_numpy()
    n = len(y)
    attrs, vocab, (codes,) = _encode([pooled_train], rules)
    ante = be.equality_match(be.asarray(codes), _rule_codes(rules, attrs, vocab))
    supp_sets, weights = [], []
    for j in range(len(rules)):
        s = be.and_(be.row(ante, j), be.from_bool(be.asarray(y == decisions[j])))
        supp_sets.append(s)
        weights.append(be.popcount(s))
    support = (np.ascontiguousarray(be.to_host(be.to_bool(be.stack(supp_sets), n))) if rules
               else np.empty((0, n), dtype=bool))
    sizes = pooled_train[target].astype(str).value_counts().to_dict()
    return RuleContext(
        rules=rules, decisions=decisions, classes=classes, rule_class=rule_class,
        support=support, weights=np.asarray(weights, dtype=float),
        class_sizes={str(k): int(v) for k, v in sizes.items()},
        default_class=str(default_class),
        is_empty=np.asarray([len(r.conditions) == 0 for r in rules], dtype=bool),
    ), [int(w) for w in weights]
