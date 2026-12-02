"""Independent brute-force DRSA oracle (NumPy, written from the definitions, shares no code with the baseline).

Used only by tests to check the paper baseline:
  x D_P y  <=>  for all q in P: x_q >= y_q (gain) / x_q <= y_q (cost)
  lower(Cl_t^>=) = {x : D_P^+(x) subset Cl_t^>=},   upper(Cl_t^>=) = {x : D_P^-(x) meets Cl_t^>=}
  lower(Cl_t^<=) = {x : D_P^-(x) subset Cl_t^<=},   upper(Cl_t^<=) = {x : D_P^+(x) meets Cl_t^<=}
and the certain-rule properties DOMLEM output must satisfy.
"""
from __future__ import annotations

import numpy as np


def dominance_matrix(X: np.ndarray, gain: np.ndarray) -> np.ndarray:
    """D[i, j] = True iff object i dominates object j (at least as good on every criterion)."""
    s = np.where(gain, 1.0, -1.0)
    Y = X * s
    return np.all(Y[:, None, :] >= Y[None, :, :], axis=2)


def approximations(X: np.ndarray, gain: np.ndarray, rank: np.ndarray, n_classes: int):
    D = dominance_matrix(X, gain)              # D[i, j]: i dominates j
    plus = D.T                                 # plus[x, y]: y dominates x  -> row x = D_P^+(x)
    minus = D                                  # minus[x, y]: x dominates y -> row x = D_P^-(x)
    out = {}
    for t in range(2, n_classes + 1):
        u = rank >= t
        lower = np.all(~plus | u[None, :], axis=1)
        upper = np.any(minus & u[None, :], axis=1)
        out[f"upward>={t}"] = (u, lower, upper)
    for t in range(1, n_classes):
        u = rank <= t
        lower = np.all(~minus | u[None, :], axis=1)
        upper = np.any(plus & u[None, :], axis=1)
        out[f"downward<={t}"] = (u, lower, upper)
    return out


def cover(X: np.ndarray, cols: list, conditions) -> np.ndarray:
    hit = np.ones(len(X), dtype=bool)
    for name, op, thr in conditions:
        v = X[:, cols.index(name)]
        hit &= (v >= thr) if op == ">=" else (v <= thr)
    return hit
