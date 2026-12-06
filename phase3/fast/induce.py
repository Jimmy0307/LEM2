"""Phase-3-side copy of frozen ``fedrs.induce.induce_client`` / ``induce_federation`` (CLASSICAL mode only).

Identical except for two exact substitutions:
* the reduct comes from ``phase3.fast.reduct.select_minimum_reduct_fast`` (same ReductSelectionResult as the frozen
  ``roughset.reduct.select_minimum_reduct``; proof and oracle tests in EXACT_REDUCT_CORRECTNESS.md);
* frozen LEM2 receives only the reduct columns + decision (``induce_lem2`` reads nothing else; it resets the index).
Rules, provenance, positive-region fractions (frozen ``beta_positive_mask``), class counts and LocalModel fields are
produced by the frozen code. The frozen ``fedrs/induce.py`` hard-imports the frozen reduct, hence this copy.
"""
from __future__ import annotations

from time import perf_counter
from typing import Dict, Mapping, Sequence

import pandas as pd

from fedrs.induce import LocalModel, beta_positive_mask
from roughset.pipeline import induce_lem2_on_reduct
from roughset.reduct import select_minimum_reduct

from .reduct import ReductStats, select_minimum_reduct_fast


def lem2_frame(df: pd.DataFrame, reduct: Sequence[str], target: str, slim: bool) -> pd.DataFrame:
    return df[list(reduct) + [target]] if slim else df


def induce_client_fast(name: str, df: pd.DataFrame, cond_cols: Sequence[str], target: str, opts, stats=None,
                       reduct_log=None) -> LocalModel:
    counts = {str(k): int(v) for k, v in df[target].astype(str).value_counts().items()}
    started = perf_counter()
    if opts.fast_reduct:
        rs = ReductStats()
        sel = select_minimum_reduct_fast(df, list(cond_cols), target, core_pruning=opts.core_pruning, stats=rs)
        if stats is not None:
            stats.setdefault("reduct", []).append({"client": name, **rs.as_dict()})
    else:
        sel = select_minimum_reduct(df, list(cond_cols), target)
    reduct, n_cand = tuple(sel.selected_reduct), sel.candidate_count
    if reduct_log is not None:
        reduct_log[name] = sel
    t_reduct = perf_counter() - started
    started = perf_counter()
    rules = tuple(induce_lem2_on_reduct(lem2_frame(df, reduct, target, opts.slim_lem2), list(reduct), target,
                                        source=name))
    t_lem2 = perf_counter() - started
    pos_full = float(beta_positive_mask(df, cond_cols, target, 1.0).mean()) if len(df) else float("nan")
    pos_red = float(beta_positive_mask(df, reduct, target, 1.0).mean()) if len(df) else float("nan")
    return LocalModel(name, len(df), counts, reduct, n_cand, rules, t_reduct, t_lem2, pos_full, pos_red,
                      extra={"mode": "CLASSICAL", "beta": 1.0})


def induce_federation_fast(clients: Mapping[str, pd.DataFrame], cond_cols: Sequence[str], target: str, opts,
                           stats=None, reduct_log=None) -> Dict[str, LocalModel]:
    return {name: induce_client_fast(name, df, cond_cols, target, opts, stats, reduct_log)
            for name, df in clients.items()}
