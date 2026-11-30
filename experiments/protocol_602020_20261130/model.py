"""True 80(60/20)/20 arm requested at the meeting: 60 % train, 20 % validation, 20 % test (of all rows).

The existing protocol comparison (experiments/protocol_compare_20261128) uses 80(64/16)/20. This arm
keeps the SAME outer 20 % test rows (outer stratified split with `seed`, exactly as
fedrs.experiment.nested_split) and splits the outer 80 % as 75/25 (seed + 1000), giving 60/20/20.
Every model asserts that its test row IDs equal nested_split's, so results pair row-for-row with the
main 188x42 run, HOLDOUT_80_20 and NESTED_64_16_20. Induction, discretisation, partitioning and
scoring are reused unchanged from protocol_compare_20261128.
"""
import resource
from time import perf_counter

from experiments.full_scale_20261118.model import SCENARIOS
from experiments.protocol_compare_20261128.model import _clients, _feature_types, _score_split
from fedrs.experiment import fit_model, nested_split
from roughset.splitting import stratified_train_test_split

PROTOCOLS = ("NESTED_60_20_20",)
VARIANTS = ("A_ALL_RULES", "B2_TRUE_AS_FALLBACK")
INNER_VALIDATION_SHARE = 0.25          # 25 % of the outer 80 % = 20 % of all rows


def split_60_20_20(frame, target, seed):
    """Outer split identical to nested_split (test = 20 %), inner 75/25 -> train 60 %, val 20 %."""
    raw = frame.copy().reset_index(drop=True)
    raw["__row_id__"] = range(len(raw))
    outer, test = stratified_train_test_split(raw, target, 0.2, seed)
    train, val = stratified_train_test_split(outer, target, test_ratio=INNER_VALIDATION_SHARE, seed=1000 + seed)
    ids = [set(x["__row_id__"]) for x in (train, val, test)]
    if ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2] or len(ids[0] | ids[1] | ids[2]) != len(raw):
        raise AssertionError("train/val/test leakage or lost rows")
    return train, val, test


def assert_same_test_rows(frame, target, seed, test):
    _, _, reference = nested_split(frame, target, seed)
    if sorted(reference["__row_id__"]) != sorted(test["__row_id__"]):
        raise AssertionError("outer test rows differ from nested_split; pairing would be invalid")


def run_model(source, dataset, seed, scenario):
    started = perf_counter()
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario}")
    train, val, test = split_60_20_20(source.frame, source.target, seed)
    assert_same_test_rows(source.frame, source.target, seed, test)
    protocol = PROTOCOLS[0]
    clients, attempts, status, distribution, alpha, system, n_clients = _clients(train, source, seed, scenario)
    continuous, categorical = _feature_types(train, source, seed)
    t0 = perf_counter()
    fm = fit_model(source.features, continuous, categorical, source.target, clients, train, val, test,
                   "EQUAL_WIDTH_3", "CLASSICAL", 1.0)
    fixed = dict(dataset=dataset, seed=seed, distribution=distribution, dirichlet_alpha=alpha, system=system,
                 client_count=n_clients, train_rows=len(train), rule_count=len(fm.rules))
    rows = []
    for split in ("val", "test"):
        rows.extend(_score_split(fm, fm.frames[split], source.target, fixed, protocol, split))
    timing = {"dataset": dataset, "seed": seed, "scenario": scenario,
              protocol: {"partition_status": status, "partition_attempts": attempts, **fm.timings,
                         "rules": len(fm.rules), "seconds": perf_counter() - t0,
                         "train_rows": len(train), "val_rows": len(val), "test_rows": len(test),
                         "continuous_features": list(continuous), "categorical_features": list(categorical)},
              "wall_seconds": perf_counter() - started,
              "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0}
    return {"rows": rows, "timing": timing}
