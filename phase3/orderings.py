"""Feature orderings and budget subsets (label use: MI_TRAIN reads TRAINING labels of the protocol only).

SOURCE    source order of the full feature list.
MI_TRAIN  descending mutual information I(feature; class) on the protocol's TRAINING rows, features
          discretized by the frozen EQUAL_WIDTH_3 fitted on those training rows; ties -> source order.
          Validation and test labels are never read.
RANDOM    permutation by default_rng([ORDERING_SEED, seed, 1]) (label-free; same for every protocol).
NOISE     budget k = first k - m SOURCE features + m label-free noise columns, m = max(1, floor(0.25 k + 0.5)),
          values uniform over 3 levels from default_rng([ORDERING_SEED, seed, 2]) indexed by __row_id__.
A budget k is NOT_APPLICABLE when k >= full feature count (k == n would duplicate FULL; k > n has too few).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from fedrs import discretize as dz

from .config import BUDGETS, DISCRETIZER, NOISE_LEVELS, NOISE_SHARE, ORDERING_SEED

NOISE_PREFIX = "__noise_"


def budgets_for(n_full: int):
    out = []
    for k in BUDGETS:
        status = "APPLICABLE" if k < n_full else ("NOT_APPLICABLE_DUPLICATES_FULL" if k == n_full
                                                   else "NOT_APPLICABLE_TOO_FEW_FEATURES")
        out.append((f"F{k}", k, status))
    out.append(("FULL", n_full, "APPLICABLE"))
    return out


def mutual_information(x: np.ndarray, y: np.ndarray) -> float:
    """Plug-in MI in nats from the contingency table of two discrete arrays."""
    xi = pd.factorize(pd.Series(x).astype(str))[0]
    yi = pd.factorize(pd.Series(y).astype(str))[0]
    table = np.zeros((xi.max() + 1, yi.max() + 1))
    np.add.at(table, (xi, yi), 1.0)
    p = table / table.sum()
    px, py = p.sum(axis=1, keepdims=True), p.sum(axis=0, keepdims=True)
    nz = p > 0
    return float((p[nz] * np.log(p[nz] / (px @ py)[nz])).sum())


def mi_scores(train: pd.DataFrame, features, continuous, categorical, target) -> dict:
    cut = dz.fit_method(DISCRETIZER, {"train": train}, list(continuous), target, list(categorical))
    disc = dz.apply_cuts(train, cut, target, list(categorical))
    cond = dz.condition_columns(features, continuous)
    y = disc[target].astype(str).to_numpy()
    return {f: mutual_information(disc[c].to_numpy(), y) for f, c in zip(features, cond)}


def order_features(kind, features, seed, train=None, continuous=(), categorical=(), target=None):
    feats = list(features)
    if kind in ("SOURCE", "NOISE"):
        return feats, {}
    if kind == "RANDOM":
        perm = np.random.default_rng([ORDERING_SEED, seed, 1]).permutation(len(feats))
        return [feats[i] for i in perm], {}
    if kind == "MI_TRAIN":
        mi = mi_scores(train, feats, continuous, categorical, target)
        pos = {f: i for i, f in enumerate(feats)}
        return sorted(feats, key=lambda f: (-round(mi[f], 12), pos[f])), mi
    raise ValueError(kind)


def n_noise(k: int) -> int:
    return max(1, int(math.floor(NOISE_SHARE * k + 0.5)))


def noise_columns(row_ids: np.ndarray, n_rows_total: int, m: int, seed: int) -> dict:
    """Label-free noise; a value is a function of (seed, column, __row_id__) only."""
    rng = np.random.default_rng([ORDERING_SEED, seed, 2])
    table = rng.integers(0, NOISE_LEVELS, size=(m, n_rows_total))
    return {f"{NOISE_PREFIX}{j}": np.asarray([f"n{v}" for v in table[j, row_ids]], dtype=object) for j in range(m)}


def budget_features(kind, ordered, k):
    if kind == "NOISE":
        m = n_noise(k)
        return ordered[:max(0, k - m)] + [f"{NOISE_PREFIX}{j}" for j in range(m)]
    return ordered[:k]


def add_noise(frame: pd.DataFrame, m: int, seed: int, n_rows_total: int) -> pd.DataFrame:
    out = frame.copy()
    for name, values in noise_columns(out["__row_id__"].astype(int).to_numpy(), n_rows_total, m, seed).items():
        out[name] = values
    return out
