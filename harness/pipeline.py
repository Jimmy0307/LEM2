"""Shared pipeline (equality-rule algorithms), result writer with checkpoint/resume, and CLI."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import pandas as pd

from fedrs import discretize as dz
from fedrs.induce import union_rules
from fedrs.metrics import scores
from fedrs.predict import POLICIES, build_context, candidate_profile, match_matrix, resolve_scalable, variant_matrix
from roughset.evaluation import majority_class_from_clients

from .components import ADAPTERS, DatasetRegistry, LegacySourceLevelMissing, SplitManager, feature_types, partition
from .contracts import PROTOCOL_LABELS, SCENARIOS

VARIANTS = ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK")
HARNESS_VERSION = "common-harness-v0.1-20261130"


def _ids_sha(frame):
    return hashlib.sha256(json.dumps(sorted(int(i) for i in frame["__row_id__"])).encode()).hexdigest()


def _score(frame, rules, ctx, target, split, fixed):
    truth = frame[target].astype(str).to_numpy()
    M = match_matrix(frame, rules)
    rows = []
    for variant in VARIANTS:
        mv = variant_matrix(M, ctx, variant)
        prof = candidate_profile(mv, ctx, truth)
        n, no_match = len(truth), int(prof["no_hit"].sum())
        base = {**fixed, "split": split, "eval_rows": n, "rule_variant": variant, "no_match_count": no_match,
                "coverage_pct": 100.0 * (n - no_match) / n,
                "candidate_coverage_pct": 100.0 * float(prof["truth_in_candidates"].mean()),
                "conflict_rate_pct": 100.0 * float(prof["multi"].mean())}
        for policy in POLICIES:
            s = scores(truth, resolve_scalable(mv, ctx, policy))
            rows.append({**base, "selection_policy": policy, "accuracy_pct": 100.0 * s["accuracy"],
                         "balanced_accuracy_pct": 100.0 * s["ba"]})
    return rows


def run_one(data, seed, scenario, protocol, algorithm, missing=None):
    """One model -> rows for every (split, variant, policy). Equality-rule algorithms only."""
    started = perf_counter()
    adapter = ADAPTERS[algorithm]()
    if adapter.representation not in ("EQUALITY_RULES", "ORDERED_DECISION_LIST"):
        raise NotImplementedError(f"{algorithm}: representation {adapter.representation} needs its own matcher")
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    (missing or LegacySourceLevelMissing()).check(data)
    sp = SplitManager().split(data, seed, protocol)
    raw_clients = partition(sp.train, data.target, seed, scenario)
    continuous, categorical = feature_types(data, sp.train)
    # Same steps and order as fedrs.experiment.fit_model (discretizer fitted on training clients only).
    cut = dz.fit_method("EQUAL_WIDTH_3", raw_clients, continuous, data.target, categorical)
    cond = dz.condition_columns(data.features, continuous)
    clients = {k: dz.apply_cuts(v, cut, data.target, categorical) for k, v in raw_clients.items()}
    frames = {k: dz.apply_cuts(v, cut, data.target, categorical) for k, v in (("val", sp.val), ("test", sp.test)) if len(v)}
    local = adapter.induce(clients, cond, data.target, seed)
    rules, provenance = union_rules(local)
    pooled = pd.concat(list(clients.values()), ignore_index=True)
    ctx = build_context(rules, pooled, data.target, majority_class_from_clients(clients, data.target))
    fixed = {"dataset": data.dataset_id, "seed": seed, "scenario": scenario, "protocol": protocol,
             "algorithm": algorithm, "train_rows": len(sp.train), "rule_count": len(rules)}
    rows = []
    for split, frame in frames.items():
        rows += _score(frame, rules, ctx, data.target, split, fixed)
    meta = {"harness": HARNESS_VERSION, "protocol_label": PROTOCOL_LABELS[protocol], "row_order": sp.row_order,
            "algorithm_label": adapter.label, "representation": adapter.representation, "semantics": adapter.semantics,
            "canonical": adapter.canonical, "missing_strategy": (missing or LegacySourceLevelMissing()).name,
            "prepared_sha256": data.prepared_sha256,
            "row_id_sha256": {k: _ids_sha(v) for k, v in (("train", sp.train), ("val", sp.val), ("test", sp.test))},
            "client_rule_counts": {k: len(v.rules) for k, v in local.items()},
            "wall_seconds": perf_counter() - started}
    return {"rows": rows, "meta": meta}


class ResultWriter:
    """One JSON per model; manifest guard; resume skips verified existing checkpoints."""

    def __init__(self, out, manifest):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        m = self.out / "HARNESS_MANIFEST.json"
        if m.exists() and json.loads(m.read_text()) != manifest:
            raise ValueError("manifest changed; use a new output directory")
        m.write_text(json.dumps(manifest, indent=2, sort_keys=True))
        self.manifest = manifest

    def path(self, dataset, seed, scenario, protocol, algorithm):
        return self.out / algorithm / protocol / dataset.replace(":", "__", 1) / f"seed{seed:02d}__{scenario}.json"

    def done(self, *key):
        p = self.path(*key)
        if not p.exists():
            return False
        rec = json.loads(p.read_text())
        expected = len(POLICIES) * len(VARIANTS) * (1 if key[3] == "80_20" else 2)
        if len(rec["rows"]) != expected:
            raise ValueError(f"corrupt checkpoint {p}")
        return True

    def write(self, record, *key):
        p = self.path(*key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, default=float))
        tmp.replace(p)


def main():
    ap = argparse.ArgumentParser(description="common harness pilot runner (small scale only)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--algorithm", required=True, choices=sorted(ADAPTERS))
    ap.add_argument("--datasets", required=True, help="comma list of registry ids, e.g. PMLB:bupa")
    ap.add_argument("--seeds", default="1,2")
    ap.add_argument("--protocols", default="64_16_20,60_20_20,80_20")
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--max-models", type=int, default=400, help="safety cap: harness is not for full runs")
    ap.add_argument("--csv-cache", default="", help="SHA-verified CSV source cache (environments without pyarrow)")
    ap.add_argument("--export-csv-cache", default="", help="write the CSV cache for --datasets and exit")
    a = ap.parse_args()
    if a.export_csv_cache:
        DatasetRegistry().export_csv_cache(a.datasets.split(","), Path(a.export_csv_cache))
        print(json.dumps({"exported": a.datasets.split(","), "to": a.export_csv_cache}))
        return 0
    keys = [(d, int(s), sc, p) for d in a.datasets.split(",") for s in a.seeds.split(",")
            for sc in a.scenarios.split(",") for p in a.protocols.split(",")]
    if len(keys) > a.max_models:
        raise SystemExit(f"{len(keys)} models exceed --max-models {a.max_models}; full runs need explicit approval")
    w = ResultWriter(a.out, {"harness": HARNESS_VERSION, "algorithm": a.algorithm, "keys": len(keys)})
    reg, done, failed = DatasetRegistry(csv_cache=a.csv_cache or None), 0, []
    for d, s, sc, p in keys:
        if w.done(d, s, sc, p, a.algorithm):
            continue
        try:
            w.write(run_one(reg.load(d), s, sc, p, a.algorithm), d, s, sc, p, a.algorithm)
            done += 1
        except Exception as exc:  # recorded, never silently dropped
            failed.append({"key": [d, s, sc, p], "error": f"{type(exc).__name__}: {exc}"[:300]})
    (Path(a.out) / f"RUN_SUMMARY_{a.algorithm}.json").write_text(json.dumps({"new": done, "failed": failed}, indent=1))
    print(json.dumps({"algorithm": a.algorithm, "new": done, "failed": len(failed)}))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
