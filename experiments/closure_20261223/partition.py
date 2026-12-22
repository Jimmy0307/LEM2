"""Client partitions and their ownership audit.

Every function returns {client: integer positions into the training frame}. Positions, not copied rows, are the unit,
so disjointness / union / size invariants can be checked exactly.

RANDOM_PERM      E1  one random permutation cut into C consecutive parts (no replacement, sizes differ by <= 1)
STRATIFIED       E2  the frozen roughset.federated.stratified_client_partition
DIRICHLET_a      E3  the frozen roughset.federated.dirichlet_label_skew_partition with alpha a
UNEQUAL          E4  random permutation cut 60/30/10
GROUP            E5  whole subjects are assigned to clients
OVERLAP_BOOT     negative control: each client draws n/C rows WITH replacement from the pooled training set.
                 This is the situation the advisor worries about; it is not a valid federated ownership model.
"""
from __future__ import annotations

from typing import Dict, Sequence

import numpy as np
import pandas as pd

from roughset.federated import dirichlet_label_skew_partition, stratified_client_partition

UNEQUAL_SHARES = (0.6, 0.3, 0.1)
Parts = Dict[str, np.ndarray]


def _name(parts: Sequence) -> Parts:
    return {f"Client_{i}": np.asarray(p, dtype=int) for i, p in enumerate(parts, 1)}


def random_permutation(n: int, n_clients: int, seed: int) -> Parts:
    if not 1 <= n_clients <= n:
        raise ValueError("need 1 <= n_clients <= n")
    return _name(np.array_split(np.random.default_rng(seed).permutation(n), n_clients))


def unequal(n: int, seed: int, shares=UNEQUAL_SHARES) -> Parts:
    if not np.isclose(sum(shares), 1.0) or min(shares) <= 0:
        raise ValueError("shares must be positive and sum to 1")
    cuts = np.round(np.cumsum(shares)[:-1] * n).astype(int)
    parts = np.split(np.random.default_rng(seed).permutation(n), cuts)
    if min(map(len, parts)) == 0:
        raise ValueError("a client would be empty")
    return _name(parts)


def group_aware(groups, n_clients: int, seed: int) -> Parts:
    """Random order of subjects; each subject goes to the client that currently has the fewest rows."""
    groups = np.asarray(groups)
    names = np.array(sorted(set(groups.tolist())))
    if len(names) < n_clients:
        raise ValueError(f"{len(names)} groups cannot fill {n_clients} clients")
    buckets: list = [[] for _ in range(n_clients)]
    for g in np.random.default_rng(seed).permutation(names):
        rows = np.flatnonzero(groups == g)
        min(buckets, key=len).extend(rows.tolist())
    return _name(buckets)


def overlap_bootstrap(n: int, n_clients: int, seed: int) -> Parts:
    rng = np.random.default_rng(seed)
    return _name([rng.integers(0, n, len(p)) for p in np.array_split(np.arange(n), n_clients)])


def _frozen(train: pd.DataFrame, target: str, fn, **kw) -> Parts:
    tagged = train.reset_index(drop=True)[[target]].assign(__pos__=np.arange(len(train)))
    return _name([d["__pos__"].to_numpy() for d in fn(tagged, target_col=target, **kw).values()])


def make(kind: str, train: pd.DataFrame, target: str, seed: int, n_clients: int = 3) -> Parts:
    n = len(train)
    if kind == "RANDOM_PERM":
        return random_permutation(n, n_clients, seed)
    if kind == "STRATIFIED":
        return _frozen(train, target, stratified_client_partition, n_clients=n_clients, seed=seed)
    if kind.startswith("DIRICHLET_"):
        return _frozen(train, target, dirichlet_label_skew_partition, n_clients=n_clients, seed=seed,
                       alpha=float(kind.split("_")[1]))
    if kind == "UNEQUAL":
        return unequal(n, seed)
    if kind == "GROUP":
        return group_aware(train["__subject__"].to_numpy(), n_clients, seed)
    if kind == "OVERLAP_BOOT":
        return overlap_bootstrap(n, n_clients, seed)
    raise ValueError(kind)


def audit(parts: Parts, train: pd.DataFrame, features: Sequence[str], target: str) -> dict:
    """Ownership invariants plus content-level duplication (same profile held by several clients)."""
    n = len(train)
    allpos = np.concatenate(list(parts.values()))
    sets = [set(p.tolist()) for p in parts.values()]
    k = len(sets)
    shared = [len(sets[i] & sets[j]) for i in range(k) for j in range(i + 1, k)]
    profile = train.groupby(list(features), sort=False, dropna=False).ngroup().to_numpy()
    owner = np.zeros((profile.max() + 1, k), dtype=bool)
    for c, p in enumerate(parts.values()):
        owner[profile[p], c] = True
    multi = owner.sum(axis=1) >= 2
    y = train[target].astype(str)
    pooled = y.value_counts(normalize=True)
    tv = [0.5 * float((y.iloc[p].value_counts(normalize=True).reindex(pooled.index, fill_value=0) - pooled).abs().sum())
          for p in parts.values()]
    out = {
        "sizes": [len(p) for p in parts.values()],
        "disjoint": sum(shared) == 0,
        "union_complete": set(allpos.tolist()) == set(range(n)),
        "size_sum_ok": len(allpos) == n,
        "within_client_repeats": int(sum(len(p) - len(s) for p, s in zip(parts.values(), sets))),
        "rows_shared_by_clients": int(sum(shared)),
        "rows_never_assigned": n - len(set(allpos.tolist())),
        "rows_with_profile_in_2plus_clients_pct": 100 * float(multi[profile].mean()),
        "label_skew_tv": float(np.mean(tv)),
        "single_class_clients": int(sum(y.iloc[p].nunique() == 1 for p in parts.values())),
    }
    out["row_status"] = ("ROW_DISJOINT_VERIFIED" if out["disjoint"] and out["union_complete"] and out["size_sum_ok"]
                         else "ROW_OVERLAP_PRESENT")
    if "__subject__" in train:
        g = train["__subject__"].to_numpy()
        gs = [set(g[p]) for p in parts.values()]
        both = set().union(*[gs[i] & gs[j] for i in range(k) for j in range(i + 1, k)]) if k > 1 else set()
        out["subjects_in_2plus_clients"] = len(both)
        out["subject_status"] = "SUBJECT_DISJOINT_VERIFIED" if not both else "SUBJECT_OVERLAP_PRESENT"
    else:
        out["subject_status"] = "SUBJECT_DISJOINT_UNVERIFIABLE"
    return out
