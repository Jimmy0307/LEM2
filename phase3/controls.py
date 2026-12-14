"""Mechanism controls C0/C1/F0-F4 (+ greedy-labelled C1G/F2G) on the frozen V1 steps.

Every arm uses the frozen SplitManager, IID partition, EQUAL_WIDTH_3 discretizer fitted on the training clients,
frozen LEM2 (roughset.pipeline.induce_lem2_on_reduct), UNION in client order, frozen default class
(majority_class_from_clients) and the frozen six policies / two variants. Only the reduct input and the client
layout change, as declared in config.CONTROLS. Nothing here changes a mathematical definition.

V3 (Amendment A5): the same steps, with proven-identical Phase-3-side replacements selected by exec_config.Opts
(compressed exact reduct, iterative greedy partitions, one discretization per budget for the shared-layout arms,
bitset support unions, one pattern dedup for all policies, cached string columns, B2 reuse). F3 and F4 always fit
and apply their own discretization and run their own model computation (independent parity, decision Q8).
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
from v4.lem2_bitset import induce_lem2_on_reduct
from roughset.reduct import select_minimum_reduct
from roughset.reduct_fast import greedy_pos

from .evidence import correct_by_state, state_counts
from .config import CONTROLS, DISCRETIZER, MAX_EXACT_FEATURES, VARIANTS
from .exec_config import OPTS
from .fast.greedy import cache_entries_for
from .fast.greedy_compressed import greedy_pos_compressed as greedy_pos_iter
from .fast.induce import induce_federation_fast, lem2_frame
from .fast.predict import SupportBitsets, resolve_policies
from .fast.reduct import ReductStats, reduct_input_key, select_minimum_reduct_fast

SHARED_LAYOUT_SYSTEMS = ("CENTRALIZED", "FED_IID")      # arms that may use the budget-level discretization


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


def _local(name, df, cond, target, reduct, n_cand, t_red, opts=None):
    opts = opts or OPTS
    t0 = perf_counter()
    rules = tuple(induce_lem2_on_reduct(lem2_frame(df, reduct, target, opts.slim_lem2), list(reduct), target,
                                        source=name))
    t_lem = perf_counter() - t0
    counts = {str(k): int(v) for k, v in df[target].astype(str).value_counts().items()}
    pos_full = float(beta_positive_mask(df, cond, target, 1.0).mean()) if len(df) else float("nan")
    pos_red = float(beta_positive_mask(df, reduct, target, 1.0).mean()) if len(df) else float("nan")
    return LocalModel(name, len(df), counts, tuple(reduct), n_cand, rules, t_red, t_lem, pos_full, pos_red)


def exact_cap_message(reduct_mode, cond):
    if reduct_mode.startswith("EXACT") and len(cond) > MAX_EXACT_FEATURES:
        return f"EXACT_REDUCT_NOT_ATTEMPTED: {len(cond)} attributes > MAX_EXACT_FEATURES={MAX_EXACT_FEATURES}"
    return None


def induce_arm(clients, cond, target, reduct_mode, global_reduct=None, opts=None, perf=None, reduct_log=None):
    opts = opts or OPTS
    msg = exact_cap_message(reduct_mode, cond)
    if msg:
        raise ResourceBlocked(msg)
    if reduct_mode == "EXACT_LOCAL":
        if not opts.fast_reduct and not opts.slim_lem2:
            return induce_federation(clients, cond, target, "CLASSICAL", 1.0)        # frozen V1 path
        return induce_federation_fast(clients, cond, target, opts, perf, reduct_log)   # identical LocalModels
    out = {}
    for name, df in clients.items():
        t0 = perf_counter()
        if reduct_mode == "NONE":
            red, n = tuple(cond), 1
        elif reduct_mode == "EXACT_GLOBAL":
            red, n = tuple(global_reduct), 1
        elif reduct_mode == "GREEDY_LOCAL":
            if opts.greedy_iter:
                red = tuple(greedy_pos_iter(df, cond, target, cache_entries_for(len(df), opts.greedy_cache_bytes),
                                            stats=perf).selected)
            else:
                red = tuple(greedy_pos(df, cond, target).selected)
            n = -1
        else:
            raise ValueError(reduct_mode)
        out[name] = _local(name, df, cond, target, red, n, perf_counter() - t0, opts)
    return out


def exact_global_reduct(clients, cond, target, opts=None, perf=None):
    opts = opts or OPTS
    if len(cond) > MAX_EXACT_FEATURES:
        raise ResourceBlocked("EXACT_GLOBAL_REDUCT_NOT_ATTEMPTED")
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    if opts.fast_reduct:
        rs = ReductStats()
        sel = select_minimum_reduct_fast(pooled, list(cond), target, core_pruning=opts.core_pruning, stats=rs)
        if perf is not None:
            perf.setdefault("reduct", []).append({"client": "GLOBAL", **rs.as_dict()})
    else:
        sel = select_minimum_reduct(pooled, list(cond), target)
    return tuple(sel.selected_reduct), sel.candidate_count


def global_input_key(clients, cond, target):
    """Reduct input key of the pooled IID clients (same rows as the central train -> same key as C1's)."""
    return reduct_input_key(pd.concat(list(clients.values()), ignore_index=True), list(cond), target)


class BudgetDisc:
    """One EQUAL_WIDTH_3 fit (on the training rows = union of the IID clients) and one apply per budget.

    EW3 cuts are linspace(min, max) of each continuous feature over the training clients; the union of the clients
    of every shared-layout system is the training set, so the cuts are identical. apply_cuts is a per-row map, so
    a client's discretized frame equals the discretized training rows of that client (aligned by __row_id__, with
    the client's own index). Used by C0/C1/F0/F1/F2/C1G/F2G only."""

    def __init__(self, layout, continuous, categorical, target):
        self.layout = layout
        self.cut = dz.fit_method(DISCRETIZER, {"central": layout.train}, list(continuous), target, list(categorical))
        self.train = dz.apply_cuts(layout.train, self.cut, target, categorical)
        self.frames = {k: dz.apply_cuts(v, self.cut, target, categorical)
                       for k, v in (("val", layout.val), ("test", layout.test)) if len(v)}
        self._rid = pd.Index(layout.train["__row_id__"])
        self._clients = None

    def clients(self, system):
        if system == "CENTRALIZED":
            return {"central": self.train}
        if system == "FED_IID":
            if self._clients is None:
                out = {}
                for name, raw in self.layout.iid_clients.items():
                    idx = self._rid.get_indexer(raw["__row_id__"])
                    if (idx < 0).any():
                        raise AssertionError("IID client row not in the training split")
                    d = self.train.iloc[idx].copy()
                    d.index = raw.index
                    out[name] = d
                self._clients = out
            return dict(self._clients)
        raise ValueError(system)


@dataclass
class ArmResult:
    control: str
    rows: list                     # aggregate rows (harness-compatible keys)
    evidence: dict                 # per split: per-row arrays
    rules: list                    # ordered rule table with provenance / support / precision
    reducts: dict
    meta: dict


def fit_control(control, layout: Layout, features, continuous, categorical, target, global_reduct=None, disc=None,
                opts=None, perf=None, need_candidates=True, reduct_log=None):
    opts = opts or OPTS
    spec = CONTROLS[control]
    t0 = perf_counter()
    cond = dz.condition_columns(features, continuous)
    msg = exact_cap_message(spec["reduct"], cond)
    if msg:                                    # same message as induce_arm, raised before any discretization
        raise ResourceBlocked(msg)
    if disc is not None and opts.disc_reuse and spec["system"] in SHARED_LAYOUT_SYSTEMS:
        cut, clients, frames = disc.cut, disc.clients(spec["system"]), disc.frames
    else:
        raw = raw_clients_for(layout, spec["system"])
        cut = dz.fit_method(DISCRETIZER, raw, list(continuous), target, list(categorical))
        clients = {k: dz.apply_cuts(v, cut, target, categorical) for k, v in raw.items()}
        frames = {k: dz.apply_cuts(v, cut, target, categorical) for k, v in (("val", layout.val), ("test", layout.test))
                  if len(v)}
    local = induce_arm(clients, cond, target, spec["reduct"], global_reduct, opts, perf, reduct_log)
    rules, provenance = union_rules(local)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    default = majority_class_from_clients(clients, target)
    ctx = build_context(rules, pooled, target, default)
    sb = SupportBitsets(ctx, opts.bitset_memo_limit)
    rows, evidence = [], {}
    for split, frame in frames.items():
        r, ev = score_split(frame, rules, ctx, target, split, sb=sb, opts=opts, need_candidates=need_candidates,
                            perf=perf)
        rows += r
        evidence[split] = ev
    if perf is not None:
        perf.update(sb.counters())
    meta = {"control": control, **spec, "default_class": default, "rule_count": len(rules), "cond_columns": cond,
            "discretization": {"method": cut.method, "cuts": {k: list(map(float, v)) for k, v in cut.cuts.items()}},
            "global_pos_fraction_budget": float(beta_positive_mask(pooled, cond, target, 1.0).mean()),
            "wall_seconds": perf_counter() - t0}
    reducts = {k: {"reduct": list(m.reduct), "size": len(m.reduct), "candidates": m.reduct_candidates,
                   "pos_full": m.pos_fraction_full, "pos_reduct": m.pos_fraction_reduct, "rows": m.rows,
                   "rules": len(m.rules), "reduct_seconds": m.reduct_seconds} for k, m in local.items()}
    table = rule_table(rules, provenance, ctx, clients, target, pooled=pooled if opts.rule_table_cache else None,
                       cache=opts.rule_table_cache, perf=perf)
    return ArmResult(control, rows, evidence, table, reducts, meta)


def score_split(frame, rules, ctx, target, split, sb=None, opts=None, need_candidates=True, perf=None):
    opts = opts or OPTS
    sb = sb if sb is not None else SupportBitsets(ctx, opts.bitset_memo_limit)
    truth = frame[target].astype(str).to_numpy()
    M = match_matrix(frame, rules)
    rows = []
    ev = {"row_id": frame["__row_id__"].astype(int).to_numpy(), "truth": truth}
    done = {}                                   # id(variant matrix) -> (variant, rows)
    for variant in VARIANTS:
        mv = variant_matrix(M, ctx, variant)
        if opts.b2_reuse and id(mv) in done:    # variant_matrix returned the same array: identical outputs
            src, src_rows = done[id(mv)]
            rows += [{**r, "rule_variant": variant} for r in src_rows]
            for key in [k for k in ev if k.startswith(src + "__")]:
                ev[variant + key[len(src):]] = ev[key]
            if perf is not None:
                perf["b2_reused"] = perf.get("b2_reused", 0) + 1
            continue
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
        if need_candidates or not opts.lean_evidence:
            ev[f"{variant}__candidates"] = candidate_strings(mv, ctx)
        if opts.single_dedup or opts.bitset_support:
            preds = resolve_policies(mv, ctx, POLICIES, sb, opts, perf)
        else:
            preds = {policy: resolve_scalable(mv, ctx, policy) for policy in POLICIES}
        vrows = []
        for policy in POLICIES:
            pred = preds[policy]
            s = scores(truth, pred)
            ev[f"{variant}__{policy}"] = np.asarray(pred, dtype=object)
            vrows.append({**base, **correct_by_state(state, np.asarray(pred, dtype=object) == truth),
                          "selection_policy": policy, "accuracy_pct": 100.0 * s["accuracy"],
                          "balanced_accuracy_pct": 100.0 * s["ba"], "macro_f1_pct": 100.0 * s["macro_f1"]})
        rows += vrows
        done[id(mv)] = (variant, vrows)
    return rows, ev


def candidate_strings(M, ctx):
    out = []
    for i in range(M.shape[0]):
        hit = np.flatnonzero(M[i])
        out.append("|".join(sorted({str(ctx.decisions[j]) for j in hit})))
    return np.asarray(out, dtype=object)


def rule_table(rules, provenance, ctx, clients, target, pooled=None, cache=False, perf=None):
    """Ordered rules + provenance; global (pooled-train) and per-producer local support / precision.

    cache=True keeps one str array per (frame, attribute) and per frame target instead of converting the column
    again for every rule and condition (identical values: astype(str) is deterministic)."""
    pooled = pooled if pooled is not None else pd.concat(list(clients.values()), ignore_index=True)
    strs = _StrColumns(perf) if cache else None
    table = []
    for j, r in enumerate(rules):
        g_ant = _antecedent(pooled, r, strs)
        rec = {"order": j, "conditions": [[a, str(v)] for a, v in r.conditions], "decision": str(r.decision),
               "first_source": r.source, "provenance": list(provenance[r.key]), "is_empty": not r.conditions,
               "global_support": int(ctx.weights[j]), "global_antecedent_count": int(g_ant.sum()),
               "global_precision": float(ctx.weights[j] / g_ant.sum()) if g_ant.sum() else float("nan")}
        local = {}
        for name in provenance[r.key]:
            df = clients[name]
            ant = _antecedent(df, r, strs)
            ycol = strs.get(df, target) if strs is not None else df[target].astype(str).to_numpy()
            sup = int((ant & (ycol == str(r.decision))).sum())
            local[name] = {"support": sup, "antecedent": int(ant.sum()),
                           "precision": sup / int(ant.sum()) if ant.sum() else float("nan")}
        rec["local"] = local
        table.append(rec)
    return table


class _StrColumns:
    """str view of a frame column, computed once per (frame object, column) for one rule_table call."""

    def __init__(self, perf=None):
        self._c = {}
        self._keep = []
        self.perf = perf

    def get(self, df, col):
        key = (id(df), col)
        hit = self._c.get(key)
        if hit is None:
            hit = df[col].astype(str).to_numpy()
            self._c[key] = hit
            self._keep.append(df)                 # pin the frame so id() stays unique during the call
            if self.perf is not None:
                self.perf["str_column_conversions"] = self.perf.get("str_column_conversions", 0) + 1
        elif self.perf is not None:
            self.perf["str_column_hits"] = self.perf.get("str_column_hits", 0) + 1
        return hit


def _antecedent(df, rule, strs=None):
    m = np.ones(len(df), dtype=bool)
    for a, v in rule.conditions:
        col = strs.get(df, a) if strs is not None else df[a].astype(str).to_numpy()
        m &= col == str(v)
    return m
