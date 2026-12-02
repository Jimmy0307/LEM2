"""Independent-oracle check of the DRSA exact engine beyond the golden fixtures (sizes the paper reference cannot reach
inside the pipeline timeout).  The oracle (reference_baseline/drsa/oracle.py) is brute force from the definitions and
shares no code with the engine or the paper baseline.

  gpu-python -m engines.oracle_check --backends cpu_bitset gpu_bitset --out X.csv

Checks per (backend, n, mode): approximations (union/lower/upper/boundary, every union) == oracle; and for the induced
rules (fused mode): cover recomputed by the oracle, certainty (cover subset lower), completeness (union of covers ==
lower per union), condition minimality (dropping any condition breaks certainty), non-redundancy per union, operator
direction consistent with gain/cost.  Row cap 5,000 (resource gate)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import platform
import sys
import time

import numpy as np

from reference_baseline import golden
from reference_baseline.drsa import adapter as A
from reference_baseline.drsa import oracle as O

from . import ENGINE_VERSION
from . import drsa_engine as D
from .parity import commit
from .primitives import get_backend

MAX_ROWS = 5000


def _inputs(n):
    train, _, spec = golden.synthetic_ordinal(11, n=n)
    X = train[list(spec.names)].to_numpy(dtype=float)
    gain = np.array([d == "gain" for _, d in spec.criteria])
    rank = np.asarray(spec.rank(train[spec.decision]), dtype=int)
    return train, spec, X, gain, rank


def check_approx(got, ref, labels):
    bad = []
    for key, (u, lower, upper) in ref.items():
        for part, m in (("union", u), ("lower", lower), ("upper", upper), ("boundary", upper & ~lower)):
            if set(got[key][part]) != set(labels[m]):
                bad.append(f"{key}.{part}")
    return bad


def check_rules(rules, ref, X, gain, cols, labels):
    bad, groups = [], {}
    for k, r in enumerate(rules):
        key = f"upward>={r['class_threshold']}" if r["sense"] == "upward" else f"downward<={r['class_threshold']}"
        lower = ref[key][1]
        cov = O.cover(X, cols, r["conditions"])
        if set(labels[cov]) != set(r["train_cover"]):
            bad.append(f"rule{k}.cover")
        if (cov & ~lower).any():
            bad.append(f"rule{k}.not_certain")
        if len(r["conditions"]) > 1:
            for i in range(len(r["conditions"])):
                weaker = r["conditions"][:i] + r["conditions"][i + 1:]
                if not (O.cover(X, cols, weaker) & ~lower).any():
                    bad.append(f"rule{k}.condition{i}_redundant")
        for name, op, _ in r["conditions"]:
            if op != (">=" if bool(gain[cols.index(name)]) == (r["sense"] == "upward") else "<="):
                bad.append(f"rule{k}.operator")
        groups.setdefault(key, []).append(cov)
    for key, (_, lower, _) in ref.items():
        covs = groups.get(key, [])
        union = np.any(covs, axis=0) if covs else np.zeros(len(X), dtype=bool)
        if not (union == lower).all():
            bad.append(f"{key}.incomplete")
        for i in range(len(covs)):
            others = [c for j, c in enumerate(covs) if j != i]
            rest = np.any(others, axis=0) if others else np.zeros(len(X), dtype=bool)
            if np.all(~lower | rest):
                bad.append(f"{key}.rule{i}_redundant")
    return bad


def run(backends, sizes, modes=("fused", "strict"), rule_sizes=(500, 1000, 2000)):
    rows = []
    env = {"commit": commit(), "engine_version": ENGINE_VERSION, "python": platform.python_version(),
           "executable": sys.prefix}
    for n in sizes:
        if n > MAX_ROWS:
            rows.append({"n": n, "status": "REFUSED_RESOURCE_GATE"})
            continue
        train, spec, X, gain, rank = _inputs(n)
        labels = np.asarray(train.index)
        cols = list(spec.names)
        ref = O.approximations(X, gain, rank, len(spec.class_order))
        dsha = hashlib.sha256(train.to_csv().encode()).hexdigest()
        for name in backends:
            items = [("reference", None)] if name == "reference" else [(name, m) for m in modes]
            for bname, mode in items:
                t = time.perf_counter()
                if bname == "reference":
                    got = A.approximations(train, spec)
                    rules = A.canonical_rules(A.induce(train, spec)) if n in rule_sizes else None
                else:
                    p = D.DrsaProblem(train, spec, get_backend(bname))
                    got = D.approximations(p, mode, 256)
                    rules = (A.canonical_rules(D.induce(p, mode, 256)) if (n in rule_sizes and mode == "fused")
                             else None)
                bad_a = check_approx(got, ref, labels)
                bad_r = check_rules(rules, ref, X, gain, cols, labels) if rules is not None else []
                rows.append({"backend": bname, "mode": mode or "paper", "n": n, "train_rows": len(train),
                             "unions": len(ref), "approximations_match_oracle": not bad_a,
                             "rules_checked": rules is not None, "n_rules": len(rules) if rules is not None else "",
                             "rule_properties_hold": (not bad_r) if rules is not None else "",
                             "PASS": not bad_a and not bad_r, "failures": ";".join((bad_a + bad_r)[:10]),
                             "seconds": round(time.perf_counter() - t, 3), "dataset": f"synthetic_ordinal(11, n={n})",
                             "dataset_sha256": dsha, **env})
                print(rows[-1]["backend"], rows[-1]["mode"], n, rows[-1]["PASS"], rows[-1]["failures"], flush=True)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", nargs="+", default=["cpu_bitset", "gpu_bitset"])
    ap.add_argument("--sizes", nargs="+", type=int, default=[60, 500, 1000, 2000, 2500, 5000])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = run(a.backends, a.sizes)
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return 0 if all(r.get("PASS") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
