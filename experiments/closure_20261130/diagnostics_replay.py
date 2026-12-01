"""Conflict diagnostics by PREDICTION REPLAY on a pre-declared sample (2026-11-30 closure).

Main-run checkpoints store aggregates only (no rule sets, no per-row predictions), so row-level diagnostics
need the model again. Full re-induction is NOT allowed; this replays a fixed, pre-declared SAMPLE with the
main run's own code path (experiments/full_scale_20261118/model.run_model steps; fedrs == 56e293c) and
ASSERTS that every policy's replayed test accuracy equals the stored checkpoint before using it.

Sample (fixed before running): every main-run dataset with used_rows <= --max-rows whose 168 main models
are all OK, seeds --seeds, all four scenarios. Diagnostic appendix only; not a benchmark.
"""
from __future__ import annotations

import argparse
import json
import pickle
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.full_scale_20261118.model import REGIMES
from fedrs.experiment import fit_model, nested_split
from fedrs.metrics import scores
from fedrs.partition import constrained_partition, original_partition
from fedrs.predict import POLICIES, candidate_profile, match_matrix, resolve_scalable, variant_matrix
from roughset.preprocessing import detect_feature_types

MAIN = Path("/home/user/lem2_runs/expanded_188_42seeds/checkpoints")
SCENARIOS = ("CENTRALIZED", "FED_IID", "FED_A05", "FED_A01")


def build(source, seed, scenario):
    dev, val, test = nested_split(source.frame, source.target, seed)
    if scenario == "CENTRALIZED":
        clients = {"central": dev}
    else:
        regime, _ = REGIMES[scenario]
        try:
            clients = original_partition(dev, source.target, 3, seed, regime)
        except ValueError:
            clients, _, _ = constrained_partition(dev, source.target, 3, seed, regime)
    cont, cat = (detect_feature_types(dev, source.features, unique_numeric_threshold=10)
                 if source.dynamic_types else (source.continuous, source.categorical))
    return fit_model(source.features, cont, cat, source.target, clients, dev, val, test, "EQUAL_WIDTH_3", "CLASSICAL", 1.0)


def acc(mask, y, pred):
    return float(np.mean(pred[mask] == y[mask]) * 100) if mask.any() else np.nan


def diagnose(fm, target, stored):
    frame = fm.frames["test"]
    y = frame[target].astype(str).to_numpy()
    M = match_matrix(frame, fm.rules)
    rows, pairs = [], []
    for variant in ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK"):
        mv = variant_matrix(M, fm.ctx, variant)
        prof = candidate_profile(mv, fm.ctx, y)
        nohit, multi = prof["no_hit"], prof["multi"]
        covered = ~nohit
        single = covered & ~multi
        pred = {p: np.asarray(resolve_scalable(mv, fm.ctx, p)).astype(str) for p in POLICIES}
        for p in POLICIES:
            a = 100 * scores(y, pred[p])["accuracy"]
            assert abs(a - stored[(variant, p)]) < 1e-9, ("replay mismatch", variant, p, a, stored[(variant, p)])
        stack = np.vstack([pred[p] for p in POLICIES])
        any_diff = (stack != stack[0]).any(axis=0)
        assert not (any_diff & ~multi).any(), "policies differ outside conflict rows"
        for p in POLICIES:
            correct = pred[p] == y
            rows.append(dict(rule_variant=variant, policy=p, test_rows=len(y), covered_rows=int(covered.sum()),
                             conflict_rows=int(multi.sum()), single_candidate_rows=int(single.sum()), norule_rows=int(nohit.sum()),
                             overall_accuracy_pct=float(correct.mean() * 100),
                             rule_covered_accuracy_pct=acc(covered, y, pred[p]),
                             single_candidate_accuracy_pct=acc(single, y, pred[p]),
                             conflict_only_accuracy_pct=acc(multi, y, pred[p]),
                             norule_default_accuracy_pct=acc(nohit, y, pred[p]),
                             default_prediction_share_pct=float(nohit.mean() * 100),
                             default_contribution_to_correct_pct=float((correct & nohit).sum() / max(correct.sum(), 1) * 100),
                             any_policy_disagreement_rate_pct=float(any_diff.mean() * 100)))
        for a_, b_ in combinations(POLICIES, 2):
            pairs.append(dict(rule_variant=variant, a=a_, b=b_, disagree_rows=int((pred[a_] != pred[b_]).sum()),
                              test_rows=len(y), conflict_rows=int(multi.sum())))
    return rows, pairs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-rows", type=int, default=1500)
    ap.add_argument("--seeds", default="1,2,3")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = [int(x) for x in a.seeds.split(",")]
    sample = []
    for d in sorted(MAIN.iterdir()):
        meta = d / "SOURCE.json"
        if not meta.exists():
            continue
        n_ok = sum(1 for f in d.glob("seed??__*.json") if not f.name.endswith(".failure.json"))
        if json.loads(meta.read_text())["used_rows"] <= a.max_rows and n_ok == 168:
            sample.append(d.name)
    (out / "REPLAY_SAMPLE.json").write_text(json.dumps({"max_rows": a.max_rows, "seeds": seeds, "datasets": sample}, indent=1))
    all_rows, all_pairs = [], []
    for ds in sample:
        src = MAIN / ds / "source.pkl"
        if not src.exists():
            src = Path("/home/user/lem2_runs/protocol_compare_20261128/checkpoints") / ds / "source.pkl"
        source = pickle.load(open(src, "rb"))
        for seed in seeds:
            for sc in SCENARIOS:
                rec = json.loads((MAIN / ds / f"seed{seed:02d}__{sc}.json").read_text())
                stored = {(r["rule_variant"], r["selection_policy"]): r["accuracy_pct"] for r in rec["rows"]}
                fm = build(source, seed, sc)
                rows, pairs = diagnose(fm, source.target, stored)
                key = dict(dataset=ds.replace("__", ":", 1), seed=seed, scenario=sc)
                all_rows += [{**key, **r} for r in rows]
                all_pairs += [{**key, **r} for r in pairs]
        print("DONE", ds, flush=True)
    pd.DataFrame(all_rows).to_csv(out / "CONFLICT_DIAGNOSTICS_PER_MODEL.csv.gz", index=False, compression="gzip")
    pd.DataFrame(all_pairs).to_csv(out / "PAIRWISE_DISAGREEMENT_PER_MODEL.csv.gz", index=False, compression="gzip")
    print(json.dumps({"datasets": len(sample), "models": len(all_rows) // 12, "replay_equals_checkpoint": "asserted for every policy"}))


if __name__ == "__main__":
    main()
