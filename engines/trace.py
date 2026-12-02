"""Itemised parity traces: reference (E0) vs engine/backends, and the golden payload rebuilt from each.

A trace records, per fixture, every artefact the acceptance criteria name:
  train / validation / test row ids, client allocation, reduct (LEM2), client rules in induction order, union rules
  in union order, integer support counts |Supp_G(r)|, class sizes, test match counts per rule, coverage / candidate
  coverage / conflict per variant, predictions and accuracy / BA per variant x policy, RIPPER native ordered list.
The golden payload (reference_baseline.golden schema) is re-assembled from the same objects, so a backend passes
only if BOTH every trace item AND the sealed golden payload_sha256 are identical.
"""
from __future__ import annotations

import hashlib
import json
from typing import Dict, Optional

import numpy as np
import pandas as pd

from reference_baseline import golden

TRACE_VERSION = "engine-trace-v1-20261202"


def _ids(frame) -> list:
    return sorted(int(i) for i in frame["__row_id__"])


def _rule_list(r):
    return [[[a, str(v)] for a, v in r.conditions], str(r.decision)]


def rules_json(rules):
    return [_rule_list(r) for r in rules]


def _replay_rules(items):
    from roughset.core import Rule
    return tuple(Rule(conditions=tuple((a, v) for a, v in conds), decision=d) for conds, d in items)


def _prepare(data, scenario):
    from fedrs import discretize as dz
    from harness.components import SplitManager, feature_types, partition
    sp = SplitManager().split(data, golden.FIXTURE_SEED, golden.FIXTURE_PROTOCOL)
    raw = partition(sp.train, data.target, golden.FIXTURE_SEED, scenario)
    continuous, categorical = feature_types(data, sp.train)
    cut = dz.fit_method("EQUAL_WIDTH_3", raw, continuous, data.target, categorical)
    cond = dz.condition_columns(data.features, continuous)
    clients = {k: dz.apply_cuts(v, cut, data.target, categorical) for k, v in raw.items()}
    test = dz.apply_cuts(sp.test, cut, data.target, categorical)
    return sp, raw, cond, clients, test


def equality_run(data, algorithm: str, scenario: str, be=None, induce: str = "reference",
                 replay: Optional[dict] = None):
    """be=None -> reference fedrs matching/support (E0); induce in {"reference", "engine", "replay"}."""
    from fedrs.induce import union_rules
    from fedrs.metrics import scores
    from fedrs.predict import POLICIES, candidate_profile, resolve_scalable, variant_matrix
    from fedrs import predict as ref_predict
    from harness.components import ADAPTERS
    from harness.pipeline import VARIANTS
    from roughset.evaluation import majority_class_from_clients

    ident_adapter = ADAPTERS[algorithm]
    sp, raw, cond, clients, test = _prepare(data, scenario)
    ordered = ident_adapter.representation == "ORDERED_DECISION_LIST"
    native = {}
    if induce == "reference":
        local = ident_adapter().induce(clients, cond, data.target, golden.FIXTURE_SEED)
        rules, _ = union_rules(local)
        client_rules = {k: tuple(v.rules) for k, v in local.items()}
        reducts = {k: list(v.native.get("reduct", [])) for k, v in local.items()} if algorithm == "lem2" else {}
        if ordered and scenario == "CENTRALIZED":
            native = {"native_default": local["central"].native.get("native_default"),
                      "class_order": local["central"].native.get("class_order")}
    elif induce == "engine":
        if algorithm != "lem2":
            raise NotImplementedError(f"{algorithm}: induction not ported to the exact engine in this round")
        from .lem2_engine import EngineLem2Adapter
        local = EngineLem2Adapter(be).induce(clients, cond, data.target, golden.FIXTURE_SEED)
        rules, _ = union_rules(local)
        client_rules = {k: tuple(v.rules) for k, v in local.items()}
        reducts = {k: list(v.native["reduct"]) for k, v in local.items()}
    elif induce == "replay":
        client_rules = {k: _replay_rules(v) for k, v in replay["client_rules_in_order"].items()}
        rules = _replay_rules(replay["union_rules_in_order"])
        reducts = replay.get("reducts", {})
        native = replay.get("native", {})
    else:
        raise ValueError(induce)

    pooled = pd.concat(list(clients.values()), ignore_index=True)
    default = majority_class_from_clients(clients, data.target)
    if be is None:
        ctx = ref_predict.build_context(rules, pooled, data.target, default)
        weights = [int(w) for w in ctx.support.sum(axis=1)]
        M = ref_predict.match_matrix(test, rules)
    else:
        from . import equality_eval as EV
        ctx, weights = EV.build_context(be, rules, pooled, data.target, default)
        M = EV.match_matrix(be, test, rules)
    truth = test[data.target].astype(str).to_numpy()

    trace = {"identity": {"algorithm": algorithm, "dataset": data.dataset_id, "scenario": scenario,
                          "prepared_sha256": data.prepared_sha256, "seed": golden.FIXTURE_SEED,
                          "protocol": golden.FIXTURE_PROTOCOL},
             "ids": {"train": _ids(sp.train), "validation": _ids(sp.val), "test": _ids(sp.test)},
             "client_allocation": {k: _ids(v) for k, v in sorted(raw.items())},
             "reducts": reducts,
             "client_rules_in_order": {k: rules_json(v) for k, v in sorted(client_rules.items())},
             "union_rules_in_order": rules_json(rules),
             "support_counts": weights,
             "class_sizes": dict(sorted(ctx.class_sizes.items())),
             "default_class": str(default),
             "test_match_counts": [int(c) for c in M.sum(axis=0)],
             "native": native, "variants": {}, "predictions": {}, "metrics": {}}
    rj = golden._rule_json
    payload = {"client_rules": {k: [rj(r, True) for r in v] if ordered else sorted(rj(r, False) for r in v)
                                for k, v in sorted(client_rules.items())},
               "union_rules": sorted(rj(r, False) for r in rules),
               "test_row_ids": [int(i) for i in test["__row_id__"]],
               "condition_columns": list(cond), "predictions": {}, "metrics": {}}
    for variant in VARIANTS:
        mv = variant_matrix(M, ctx, variant)
        prof = candidate_profile(mv, ctx, truth)
        vm = {"coverage_pct": 100.0 * (1 - float(prof["no_hit"].mean())),
              "candidate_coverage_pct": 100.0 * float(prof["truth_in_candidates"].mean()),
              "conflict_rate_pct": 100.0 * float(prof["multi"].mean())}
        payload["metrics"][variant] = vm
        trace["variants"][variant] = {**vm, "no_hit_rows": int(prof["no_hit"].sum()), "multi_rows": int(prof["multi"].sum())}
        for policy in POLICIES:
            pred = resolve_scalable(mv, ctx, policy)
            s = scores(truth, pred)
            key = f"{variant}|{policy}"
            payload["predictions"][key] = [str(p) for p in pred]
            payload["metrics"][key] = {"accuracy_pct": 100.0 * s["accuracy"], "balanced_accuracy_pct": 100.0 * s["ba"]}
    trace["predictions"], trace["metrics"] = payload["predictions"], payload["metrics"]
    if ordered and scenario == "CENTRALIZED":
        payload["native_ordered"] = _native_ordered(be, client_rules["central"], native, test, truth)
        trace["native_ordered"] = payload["native_ordered"]
    a = ident_adapter
    payload["identity"] = {"algorithm": algorithm, "label": a.label, "representation": a.representation,
                           "semantics": a.semantics, "canonical": a.canonical, "dataset": data.dataset_id,
                           "prepared_sha256": data.prepared_sha256, "seed": golden.FIXTURE_SEED,
                           "protocol": golden.FIXTURE_PROTOCOL, "scenario": scenario,
                           "discretization": "EQUAL_WIDTH_3 fitted on training clients"}
    return trace, payload


def _native_ordered(be, rules_c, native, test, truth):
    from fedrs.metrics import scores
    default = native.get("native_default")
    pred = np.full(len(test), default, dtype=object)
    open_ = np.ones(len(test), dtype=bool)
    if be is None:
        hits = []
        for r in rules_c:
            h = np.ones(len(test), dtype=bool)
            for a, v in r.conditions:
                h &= test[a].astype(str).to_numpy() == str(v)
            hits.append(h)
    else:
        from . import equality_eval as EV
        M = EV.match_matrix(be, test, rules_c)
        hits = [M[:, j] for j in range(M.shape[1])]
    for r, h in zip(rules_c, hits):
        hit = open_ & h
        pred[hit] = str(r.decision)
        open_ &= ~hit
    s = scores(truth, pred)
    return {"default_class": default, "class_order": native.get("class_order"),
            "predictions": [str(p) for p in pred], "accuracy_pct": 100.0 * s["accuracy"],
            "balanced_accuracy_pct": 100.0 * s["ba"], "default_rows": int(open_.sum())}


# ------------------------------------------------------------------------------------------ DRSA
def drsa_run(name: str, be=None, mode: str = "fused", block: int | None = None):
    from reference_baseline.drsa import adapter as A
    if name == "GRECO2001_TABLE1":
        train, spec = A.greco_table_1_spec()
        test, test_label = train, "RESUBSTITUTION (paper example has no test set)"
    else:
        train, test, spec = golden.synthetic_ordinal(int(name.rsplit("_", 1)[1]))
        test_label = "HOLDOUT 30% (fixture RNG)"
    stats = {}
    if be is None:
        rules = A.induce(train, spec)
        apx = A.approximations(train, spec)
        incons = A.dominance_inconsistent(train, spec)
        pred = A.predict_interval(test, rules, spec)
    else:
        from . import drsa_engine as D
        p = D.DrsaProblem(train, spec, be)
        rules = D.induce(p, mode, block, stats)
        apx = D.approximations(p, mode, block)
        incons = D.dominance_inconsistent(p, block)
        pred = D.predict_interval(be, test, rules, spec)
    canon = A.canonical_rules(rules)
    payload = {"spec": A.spec_to_json(spec), "train_index": [int(i) for i in train.index],
               "approximations": apx, "dominance_inconsistent": incons, "rules": canon, "test": test_label,
               "test_index": [int(i) for i in test.index],
               "predictions": {"lower": [int(x) for x in pred.lower], "upper": [int(x) for x in pred.upper],
                               "status": [str(x) for x in pred.status]},
               "metrics": A.interval_metrics(pred, spec.rank(test[spec.decision])),
               "identity": {"algorithm": "drsa_domlem", "fixture": name, "label": A.LABEL,
                            "representation": A.REPRESENTATION, "semantics": A.SEMANTICS}}
    trace = {"identity": {"algorithm": "drsa_domlem", "fixture": name},
             "ids": {"train": payload["train_index"], "test": payload["test_index"]},
             "approximation": {k: {"lower": v["lower"], "upper": v["upper"]} for k, v in apx.items()},
             "boundary": {k: v["boundary"] for k, v in apx.items()},
             "dominance_inconsistent": incons,
             "ordered_rules": [[r["sense"], r["class_threshold"], r["conditions"]] for r in canon],
             "support_counts": [len(r["train_cover"]) for r in canon],
             "rule_covers": [r["train_cover"] for r in canon],
             "predictions": payload["predictions"], "metrics": payload["metrics"],
             "candidate_evaluations": stats.get("candidate_evaluations")}
    return trace, payload


# ------------------------------------------------------------------------------------------ comparison
def sha(payload) -> str:
    return golden.seal(payload)["payload_sha256"]


def canonical_item(x) -> str:
    return hashlib.sha256(golden.canonical(x).encode()).hexdigest()


def compare_traces(ref: Dict, got: Dict, skip=("candidate_evaluations",)) -> Dict[str, bool]:
    """Item -> identical?  (canonical JSON equality, no tolerance)."""
    out = {}
    for k in sorted(set(ref) | set(got)):
        if k in skip:
            continue
        out[k] = golden.canonical(ref.get(k)) == golden.canonical(got.get(k))
    return out


def first_divergence(a, b, path="$"):
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k}: missing"
            d = first_divergence(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: length {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_divergence(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    return None if golden.canonical(a) == golden.canonical(b) else f"{path}: {a!r} != {b!r}"


def dump(obj) -> str:
    return json.dumps(golden._clean(obj), sort_keys=True, ensure_ascii=False, indent=1)
