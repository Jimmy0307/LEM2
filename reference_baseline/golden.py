"""Golden fixtures for the four-algorithm CPU reference baseline (Phase 1, 2026-12-02).

Small-scale functional fixtures only (resource gate below); this is NOT a benchmark and never touches the
186-dataset registry beyond the three allow-listed small datasets.

Equality-rule lane (LEM2, PRISM, RIPPER-style): exactly the common-harness steps (SplitManager -> partition ->
EQUAL_WIDTH_3 fitted on training clients -> adapter.induce -> union -> fedrs six policies x two variants).
RIPPERk lane (wittgenstein 0.3.4, isolated venv): centralized native ordered list + default class, same
discretized table. DRSA lane: paper-faithful DOMLEM on data whose criteria/class order are defined
(Greco et al. 2001 Table 1; synthetic ordinal fixtures whose semantics are defined by construction).

Each fixture is one canonical JSON (sorted keys, floats rounded to 12 digits) with `payload_sha256`.
Run one algorithm per environment:
  lem2_venv            : --algorithm lem2 | drsa_domlem
  lem2_layer2/.venv    : --algorithm prism | ripper_style   (PYTHONPATH = this worktree + vendored PRISM_Lung)
  ripper_ref_venv      : --algorithm ripperk_wittgenstein
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

FIXTURE_DATASETS = ("UCI20:iris", "UCI20:haberman", "PMLB:bupa")
FIXTURE_SEED = 1
FIXTURE_PROTOCOL = "64_16_20"
MAX_ROWS = 5000                      # resource gate for local reference fixtures
EQUALITY = ("lem2", "prism", "ripper_style")
ALGORITHMS = EQUALITY + ("ripperk_wittgenstein", "drsa_domlem")
GOLDEN_VERSION = "cpu-reference-golden-v1-20261202"


# ----------------------------------------------------------------------------------------- canonical io
def _clean(o):
    if isinstance(o, float):
        return None if o != o else round(o, 12)
    if isinstance(o, (np.floating,)):
        return _clean(float(o))
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def canonical(payload) -> str:
    return json.dumps(_clean(payload), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def seal(payload) -> dict:
    body = canonical(payload)
    return {"payload": json.loads(body), "payload_sha256": hashlib.sha256(body.encode()).hexdigest()}


def environment(packages=("numpy", "pandas", "scipy", "wittgenstein", "federated-prism", "pyarrow")) -> dict:
    vers = {}
    for p in packages:
        try:
            vers[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            vers[p] = None
    return {"python": platform.python_version(), "executable": sys.prefix, "packages": vers}


def resource_gate(frame: pd.DataFrame, dataset: str) -> None:
    if len(frame) > MAX_ROWS:
        raise SystemExit(f"RESOURCE_GATE: {dataset} has {len(frame)} rows > {MAX_ROWS}; route to Spark (not local)")


# ----------------------------------------------------------------------------------------- equality lane
def _rule_json(rule, ordered: bool):
    conds = [[a, str(v)] for a, v in (rule.conditions if ordered else sorted(rule.conditions))]
    return [conds, str(rule.decision)]


def equality_fixture(data, algorithm: str, scenario: str) -> dict:
    from fedrs import discretize as dz
    from fedrs.induce import union_rules
    from fedrs.metrics import scores
    from fedrs.predict import POLICIES, build_context, candidate_profile, match_matrix, resolve_scalable, variant_matrix
    from harness.components import ADAPTERS, SplitManager, feature_types, partition
    from harness.pipeline import VARIANTS
    from roughset.evaluation import majority_class_from_clients

    adapter = ADAPTERS[algorithm]()
    sp = SplitManager().split(data, FIXTURE_SEED, FIXTURE_PROTOCOL)
    raw_clients = partition(sp.train, data.target, FIXTURE_SEED, scenario)
    continuous, categorical = feature_types(data, sp.train)
    cut = dz.fit_method("EQUAL_WIDTH_3", raw_clients, continuous, data.target, categorical)
    cond = dz.condition_columns(data.features, continuous)
    clients = {k: dz.apply_cuts(v, cut, data.target, categorical) for k, v in raw_clients.items()}
    test = dz.apply_cuts(sp.test, cut, data.target, categorical)
    local = adapter.induce(clients, cond, data.target, FIXTURE_SEED)
    rules, _ = union_rules(local)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    ctx = build_context(rules, pooled, data.target, majority_class_from_clients(clients, data.target))
    truth = test[data.target].astype(str).to_numpy()
    M = match_matrix(test, rules)
    ordered = adapter.representation == "ORDERED_DECISION_LIST"
    out = {"client_rules": {k: [_rule_json(r, ordered) for r in v.rules] if ordered
                            else sorted(_rule_json(r, False) for r in v.rules) for k, v in sorted(local.items())},
           "union_rules": sorted(_rule_json(r, False) for r in rules),
           "test_row_ids": [int(i) for i in test["__row_id__"]],
           "condition_columns": list(cond), "predictions": {}, "metrics": {}}
    for variant in VARIANTS:
        mv = variant_matrix(M, ctx, variant)
        prof = candidate_profile(mv, ctx, truth)
        out["metrics"][variant] = {"coverage_pct": 100.0 * (1 - float(prof["no_hit"].mean())),
                                   "candidate_coverage_pct": 100.0 * float(prof["truth_in_candidates"].mean()),
                                   "conflict_rate_pct": 100.0 * float(prof["multi"].mean())}
        for policy in POLICIES:
            pred = resolve_scalable(mv, ctx, policy)
            s = scores(truth, pred)
            out["predictions"][f"{variant}|{policy}"] = [str(p) for p in pred]
            out["metrics"][f"{variant}|{policy}"] = {"accuracy_pct": 100.0 * s["accuracy"],
                                                     "balanced_accuracy_pct": 100.0 * s["ba"]}
    if ordered and scenario == "CENTRALIZED":
        rules_c = local["central"].rules
        default = local["central"].native.get("native_default")
        pred = np.full(len(test), default, dtype=object)
        open_ = np.ones(len(test), dtype=bool)
        for r in rules_c:
            hit = open_.copy()
            for a, v in r.conditions:
                hit &= test[a].astype(str).to_numpy() == str(v)
            pred[hit] = str(r.decision)
            open_ &= ~hit
        s = scores(truth, pred)
        out["native_ordered"] = {"default_class": default, "class_order": local["central"].native.get("class_order"),
                                 "predictions": [str(p) for p in pred], "accuracy_pct": 100.0 * s["accuracy"],
                                 "balanced_accuracy_pct": 100.0 * s["ba"], "default_rows": int(open_.sum())}
    out["identity"] = {"algorithm": algorithm, "label": adapter.label, "representation": adapter.representation,
                       "semantics": adapter.semantics, "canonical": adapter.canonical, "dataset": data.dataset_id,
                       "prepared_sha256": data.prepared_sha256, "seed": FIXTURE_SEED, "protocol": FIXTURE_PROTOCOL,
                       "scenario": scenario, "discretization": "EQUAL_WIDTH_3 fitted on training clients"}
    return out


def ripperk_fixture(data) -> dict:
    """wittgenstein RIPPERk (k=2), Cohen-style ordered one-vs-rest, centralized, same discretized table."""
    from experiments.ripper_reference_20261202.ripper_reference import fit_witt, ordered_predict
    from fedrs import discretize as dz
    from fedrs.metrics import scores
    from harness.components import SplitManager, feature_types, partition

    sp = SplitManager().split(data, FIXTURE_SEED, FIXTURE_PROTOCOL)
    raw = partition(sp.train, data.target, FIXTURE_SEED, "CENTRALIZED")
    continuous, categorical = feature_types(data, sp.train)
    cut = dz.fit_method("EQUAL_WIDTH_3", raw, continuous, data.target, categorical)
    cond = dz.condition_columns(data.features, continuous)
    train = dz.apply_cuts(raw["central"], cut, data.target, categorical)
    test = dz.apply_cuts(sp.test, cut, data.target, categorical)
    rules, default, meta = fit_witt(train, cond, data.target, FIXTURE_SEED)
    pred, undecided = ordered_predict(rules, default, test)
    s = scores(test[data.target].astype(str).to_numpy(), pred)
    return {"ordered_rules": [[[list(t) for t in terms], cls] for terms, cls in rules], "default_class": default,
            "class_order": meta["class_order"], "events": [list(e) for e in meta["events"]],
            "test_row_ids": [int(i) for i in test["__row_id__"]], "predictions": [str(p) for p in pred],
            "accuracy_pct": 100.0 * s["accuracy"], "balanced_accuracy_pct": 100.0 * s["ba"],
            "default_rows": int(undecided.sum()),
            "identity": {"algorithm": "ripperk_wittgenstein", "dataset": data.dataset_id, "scenario": "CENTRALIZED",
                         "prepared_sha256": data.prepared_sha256, "seed": FIXTURE_SEED, "protocol": FIXTURE_PROTOCOL,
                         "label": "wittgenstein 0.3.4 RIPPERk (k=2), Cohen-style ordered one-vs-rest; "
                                  "third-party reference, NOT Weka JRip"}}


# ----------------------------------------------------------------------------------------- DRSA lane
def synthetic_ordinal(seed: int, n: int = 60):
    """Ordinal fixture whose semantics are defined by construction: c1, c2 gain, c3 cost; latent monotone score
    plus noise, cut at tertiles into Low < Mid < High. Values on a 0.1 grid so ties and inconsistency occur."""
    from reference_baseline.drsa.adapter import DrsaSpec
    rng = np.random.default_rng(seed)
    X = np.round(rng.uniform(0, 5, size=(n, 3)), 1)
    latent = X[:, 0] + X[:, 1] - X[:, 2] + rng.normal(0, 0.8, n)
    cls = np.digitize(latent, np.quantile(latent, [1 / 3, 2 / 3]))
    frame = pd.DataFrame(X, columns=["c1", "c2", "c3"])
    frame["decision"] = np.array(["Low", "Mid", "High"])[cls]
    idx = rng.permutation(n)
    train, test = frame.iloc[np.sort(idx[: int(0.7 * n)])], frame.iloc[np.sort(idx[int(0.7 * n):])]
    spec = DrsaSpec((("c1", "gain"), ("c2", "gain"), ("c3", "cost")), "decision", ("Low", "Mid", "High"),
                    f"synthetic fixture seed {seed}: directions and class order defined by construction")
    return train, test, spec


def drsa_fixture(name: str) -> dict:
    from reference_baseline.drsa import adapter as A
    if name == "GRECO2001_TABLE1":
        train, spec = A.greco_table_1_spec()
        test, test_label = train, "RESUBSTITUTION (paper example has no test set)"
    else:
        train, test, spec = synthetic_ordinal(int(name.rsplit("_", 1)[1]))
        test_label = "HOLDOUT 30% (fixture RNG)"
    rules = A.induce(train, spec)
    pred = A.predict_interval(test, rules, spec)
    return {"spec": A.spec_to_json(spec), "train_index": [int(i) for i in train.index],
            "approximations": A.approximations(train, spec), "dominance_inconsistent": A.dominance_inconsistent(train, spec),
            "rules": A.canonical_rules(rules), "test": test_label, "test_index": [int(i) for i in test.index],
            "predictions": {"lower": pred.lower.tolist(), "upper": pred.upper.tolist(), "status": pred.status.tolist()},
            "metrics": A.interval_metrics(pred, spec.rank(test[spec.decision])),
            "identity": {"algorithm": "drsa_domlem", "fixture": name, "label": A.LABEL,
                         "representation": A.REPRESENTATION, "semantics": A.SEMANTICS}}


DRSA_FIXTURES = ("GRECO2001_TABLE1", "SYNTHETIC_ORDINAL_1", "SYNTHETIC_ORDINAL_2", "SYNTHETIC_ORDINAL_3")


# ----------------------------------------------------------------------------------------- driver
def fixtures(algorithm: str, csv_cache: str | None):
    """Yield (relative_path, fixture_payload)."""
    if algorithm == "drsa_domlem":
        for name in DRSA_FIXTURES:
            yield f"drsa_domlem/{name}.json", drsa_fixture(name)
        return
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    reg = DatasetRegistry(csv_cache=csv_cache)
    for ds in FIXTURE_DATASETS:
        data = reg.load(ds)
        resource_gate(data.frame, ds)
        stem = ds.replace(":", "__", 1)
        if algorithm == "ripperk_wittgenstein":
            yield f"{algorithm}/{stem}__seed01__CENTRALIZED.json", ripperk_fixture(data)
            continue
        for sc in SCENARIOS:
            yield f"{algorithm}/{stem}__seed01__{sc}.json", equality_fixture(data, algorithm, sc)


def main(argv=None):
    ap = argparse.ArgumentParser(description="build or verify golden fixtures (small reference fixtures only)")
    ap.add_argument("--algorithm", required=True, choices=ALGORITHMS)
    ap.add_argument("--out", required=True, help="golden directory")
    ap.add_argument("--csv-cache", default=None)
    ap.add_argument("--verify", action="store_true", help="recompute and compare with the stored fixtures")
    a = ap.parse_args(argv)
    out = Path(a.out)
    env = environment()
    results = []
    for rel, payload in fixtures(a.algorithm, a.csv_cache):
        sealed = seal(payload)
        p = out / rel
        if a.verify:
            stored = json.loads(p.read_text(encoding="utf-8"))["payload_sha256"] if p.exists() else None
            results.append({"fixture": rel, "match": stored == sealed["payload_sha256"]})
        else:
            if p.exists():
                raise SystemExit(f"{p} exists; golden fixtures are never overwritten (use --verify or a new dir)")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({**sealed, "golden_version": GOLDEN_VERSION, "environment": env},
                                    sort_keys=True, ensure_ascii=False, indent=1), encoding="utf-8")
            results.append({"fixture": rel, "payload_sha256": sealed["payload_sha256"]})
    summary = {"algorithm": a.algorithm, "mode": "verify" if a.verify else "build", "fixtures": len(results),
               "all_match": all(r.get("match", True) for r in results), "environment": env, "results": results}
    print(json.dumps(summary, indent=1))
    return 0 if summary["all_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
