"""Mechanism controls C0/C1/F0-F4 (+ greedy-labelled C1G/F2G) on the frozen V1 steps.

Every arm uses the frozen SplitManager, IID partition, EQUAL_WIDTH_3 discretizer fitted on the training clients,
frozen LEM2 (roughset.pipeline.induce_lem2_on_reduct), UNION in client order, frozen default class
(majority_class_from_clients) and the frozen six policies / two variants. Only the reduct input and the client
layout change, as declared in config.CONTROLS. Nothing here changes a mathematical definition.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np
import pandas as pd

from fedrs import discretize as dz
from fedrs.induce import LocalModel, beta_positive_mask, induce_federation, union_rules
from fedrs.metrics import scores
from fedrs.predict import POLICIES, build_context, candidate_profile, match_matrix, resolve_scalable, variant_matrix
from harness.components import SplitManager, partition
from harness.contracts import DatasetHandle
from roughset.evaluation import majority_class_from_clients
from roughset.pipeline import induce_lem2_on_reduct
from roughset.reduct import select_minimum_reduct
from roughset.reduct_fast import greedy_pos

from .evidence import correct_by_state, state_counts
from .config import CONTROLS, DISCRETIZER, MAX_EXACT_FEATURES, VARIANTS


class ResourceBlocked(RuntimeError):
    """Exact computation not attempted / not finished within the frozen resource contract."""


def ids_sha(ids) -> str:
    return hashlib.sha256(json.dumps(sorted(int(i) for i in ids)).encode()).hexdigest()


@dataclass
class Layout:
    """Split + IID allocation shared by every control of one (dataset, seed, protocol): budget-invariant."""
    protocol: str
    train: pd.DataFrame
    val: pd.DataFrame
    test: pd.DataFrame
    iid_clients: dict
    row_order: str
    hashes: dict = field(default_factory=dict)


def make_layout(frame: pd.DataFrame, target: str, seed: int, protocol: str) -> Layout:
    handle = DatasetHandle("phase3", frame, tuple(c for c in frame.columns if c != target), target, False, (), (), {}, "")
    sp = SplitManager().split(handle, seed, protocol)
    clients = partition(sp.train, target, seed, "FED_IID")
    hashes = {"train_ids_sha256": ids_sha(sp.train["__row_id__"]), "val_ids_sha256": ids_sha(sp.val["__row_id__"]),
              "test_ids_sha256": ids_sha(sp.test["__row_id__"]),
              "train_order_sha256": hashlib.sha256(json.dumps([int(i) for i in sp.train["__row_id__"]]).encode()).hexdigest(),
              "client_allocation_sha256": hashlib.sha256(json.dumps(
                  {k: sorted(int(i) for i in v["__row_id__"]) for k, v in clients.items()}, sort_keys=True).encode()).hexdigest(),
              "client_rows": {k: len(v) for k, v in clients.items()}}
    return Layout(protocol, sp.train, sp.val, sp.test, clients, sp.row_order, hashes)


def raw_clients_for(layout: Layout, system: str) -> dict:
    if system == "CENTRALIZED":
        return {"central": layout.train}
    if system == "FED_IID":
        return dict(layout.iid_clients)
    if system == "ONE_CLIENT":
        return {"client0": layout.train}
    if system == "RECOMBINE":
        pooled = pd.concat(list(layout.iid_clients.values()))
        if len(pooled) != len(layout.train) or pooled["__row_id__"].duplicated().any():
            raise AssertionError("IID partition lost or duplicated rows")
        rec = pooled.set_index("__row_id__", drop=False).loc[list(layout.train["__row_id__"])]
        rec.index = layout.train.index
        return {"recombined": rec[list(layout.train.columns)]}
    raise ValueError(system)


def _local(name, df, cond, target, reduct, n_cand, t_red):
    t0 = perf_counter()
    rules = tuple(induce_lem2_on_reduct(df, list(reduct), target, source=name))
    t_lem = perf_counter() - t0
    counts = {str(k): int(v) for k, v in df[target].astype(str).value_counts().items()}
    pos_full = float(beta_positive_mask(df, cond, target, 1.0).mean()) if len(df) else float("nan")
    pos_red = float(beta_positive_mask(df, reduct, target, 1.0).mean()) if len(df) else float("nan")
    return LocalModel(name, len(df), counts, tuple(reduct), n_cand, rules, t_red, t_lem, pos_full, pos_red)


def induce_arm(clients, cond, target, reduct_mode, global_reduct=None):
    if reduct_mode.startswith("EXACT") and len(cond) > MAX_EXACT_FEATURES:
        raise ResourceBlocked(f"EXACT_REDUCT_NOT_ATTEMPTED: {len(cond)} attributes > MAX_EXACT_FEATURES={MAX_EXACT_FEATURES}")
    if reduct_mode == "EXACT_LOCAL":
        return induce_federation(clients, cond, target, "CLASSICAL", 1.0)        # frozen V1 path
    out = {}
    for name, df in clients.items():
        t0 = perf_counter()
        if reduct_mode == "NONE":
            red, n = tuple(cond), 1
        elif reduct_mode == "EXACT_GLOBAL":
            red, n = tuple(global_reduct), 1
        elif reduct_mode == "GREEDY_LOCAL":
            red, n = tuple(greedy_pos(df, cond, target).selected), -1
        else:
            raise ValueError(reduct_mode)
        out[name] = _local(name, df, cond, target, red, n, perf_counter() - t0)
    return out


def exact_global_reduct(clients, cond, target):
    if len(cond) > MAX_EXACT_FEATURES:
        raise ResourceBlocked("EXACT_GLOBAL_REDUCT_NOT_ATTEMPTED")
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    sel = select_minimum_reduct(pooled, list(cond), target)
    return tuple(sel.selected_reduct), sel.candidate_count


@dataclass
class ArmResult:
    control: str
    rows: list                     # aggregate rows (harness-compatible keys)
    evidence: dict                 # per split: per-row arrays
    rules: list                    # ordered rule table with provenance / support / precision
    reducts: dict
    meta: dict


def fit_control(control, layout: Layout, features, continuous, categorical, target, global_reduct=None):
    spec = CONTROLS[control]
    t0 = perf_counter()
    raw = raw_clients_for(layout, spec["system"])
    cut = dz.fit_method(DISCRETIZER, raw, list(continuous), target, list(categorical))
    cond = dz.condition_columns(features, continuous)
    clients = {k: dz.apply_cuts(v, cut, target, categorical) for k, v in raw.items()}
    frames = {k: dz.apply_cuts(v, cut, target, categorical) for k, v in (("val", layout.val), ("test", layout.test)) if len(v)}
    local = induce_arm(clients, cond, target, spec["reduct"], global_reduct)
    rules, provenance = union_rules(local)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    default = majority_class_from_clients(clients, target)
    ctx = build_context(rules, pooled, target, default)
    rows, evidence = [], {}
    for split, frame in frames.items():
        r, ev = score_split(frame, rules, ctx, target, split)
        rows += r
        evidence[split] = ev
    meta = {"control": control, **spec, "default_class": default, "rule_count": len(rules), "cond_columns": cond,
            "discretization": {"method": cut.method, "cuts": {k: list(map(float, v)) for k, v in cut.cuts.items()}},
            "global_pos_fraction_budget": float(beta_positive_mask(pooled, cond, target, 1.0).mean()),
            "wall_seconds": perf_counter() - t0}
    reducts = {k: {"reduct": list(m.reduct), "size": len(m.reduct), "candidates": m.reduct_candidates,
                   "pos_full": m.pos_fraction_full, "pos_reduct": m.pos_fraction_reduct, "rows": m.rows,
                   "rules": len(m.rules), "reduct_seconds": m.reduct_seconds} for k, m in local.items()}
    return ArmResult(control, rows, evidence, rule_table(rules, provenance, ctx, clients, target), reducts, meta)


def score_split(frame, rules, ctx, target, split):
    truth = frame[target].astype(str).to_numpy()
    M = match_matrix(frame, rules)
    rows = []
    ev = {"row_id": frame["__row_id__"].astype(int).to_numpy(), "truth": truth}
    for variant in VARIANTS:
        mv = variant_matrix(M, ctx, variant)
        prof = candidate_profile(mv, ctx, truth)
        n, no_match = len(truth), int(prof["no_hit"].sum())
        base = {"split": split, "eval_rows": n, "rule_variant": variant, "no_match_count": no_match,
                "coverage_pct": 100.0 * (n - no_match) / n,
                "candidate_coverage_pct": 100.0 * float(prof["truth_in_candidates"].mean()),
                "conflict_rate_pct": 100.0 * float(prof["multi"].mean()), "rule_count": len(rules)}
        state = np.where(prof["no_hit"], "NO_RULE", np.where(prof["multi"], "CONFLICT", "SINGLE"))
        base.update(state_counts(state, prof["truth_in_candidates"]))
        ev[f"{variant}__state"] = state
        ev[f"{variant}__truth_in_candidates"] = prof["truth_in_candidates"]
        ev[f"{variant}__n_matched"] = prof["n_matched_rules"]
        ev[f"{variant}__candidates"] = candidate_strings(mv, ctx)
        for policy in POLICIES:
            pred = resolve_scalable(mv, ctx, policy)
            s = scores(truth, pred)
            ev[f"{variant}__{policy}"] = np.asarray(pred, dtype=object)
            rows.append({**base, **correct_by_state(state, np.asarray(pred, dtype=object) == truth),
                         "selection_policy": policy, "accuracy_pct": 100.0 * s["accuracy"],
                         "balanced_accuracy_pct": 100.0 * s["ba"], "macro_f1_pct": 100.0 * s["macro_f1"]})
    return rows, ev


def candidate_strings(M, ctx):
    out = []
    for i in range(M.shape[0]):
        hit = np.flatnonzero(M[i])
        out.append("|".join(sorted({str(ctx.decisions[j]) for j in hit})))
    return np.asarray(out, dtype=object)


def rule_table(rules, provenance, ctx, clients, target):
    """Ordered rules + provenance; global (pooled-train) and per-producer local support / precision."""
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    table = []
    for j, r in enumerate(rules):
        g_ant = _antecedent(pooled, r)
        rec = {"order": j, "conditions": [[a, str(v)] for a, v in r.conditions], "decision": str(r.decision),
               "first_source": r.source, "provenance": list(provenance[r.key]), "is_empty": not r.conditions,
               "global_support": int(ctx.weights[j]), "global_antecedent_count": int(g_ant.sum()),
               "global_precision": float(ctx.weights[j] / g_ant.sum()) if g_ant.sum() else float("nan")}
        local = {}
        for name in provenance[r.key]:
            df = clients[name]
            ant = _antecedent(df, r)
            sup = int((ant & (df[target].astype(str).to_numpy() == str(r.decision))).sum())
            local[name] = {"support": sup, "antecedent": int(ant.sum()),
                           "precision": sup / int(ant.sum()) if ant.sum() else float("nan")}
        rec["local"] = local
        table.append(rec)
    return table


def _antecedent(df, rule):
    m = np.ones(len(df), dtype=bool)
    for a, v in rule.conditions:
        m &= df[a].astype(str).to_numpy() == str(v)
    return m
