"""Golden / trace parity of compute backends against the CPU reference (fixtures only).

  python -m engines.parity --backends cpu_dense cpu_bitset [--blocks 1 7 64 1024] --out PARITY.csv

Lanes: lem2 (induction + evaluation on the backend), prism / ripper_style (reference rules replayed from the sealed
E0 trace, evaluation on the backend; induction NOT ported -> recorded), drsa_domlem (strict and fused approximations,
DOMLEM, interval prediction on the backend; every block size).  A row passes only if the golden payload_sha256 AND
every trace item are identical.
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import subprocess
import sys
from pathlib import Path

from reference_baseline import golden

from . import ENGINE_VERSION
from . import trace as T
from .primitives import get_backend
from .reference_traces import CACHE, GOLD, load

ITEMS_EQ = ("ids", "client_allocation", "reducts", "client_rules_in_order", "union_rules_in_order", "support_counts",
            "class_sizes", "default_class", "test_match_counts", "variants", "predictions", "metrics",
            "native_ordered")
ITEMS_DRSA = ("ids", "approximation", "boundary", "dominance_inconsistent", "ordered_rules", "support_counts",
              "rule_covers", "predictions", "metrics")


def commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(Path(__file__).resolve().parents[1]), "rev-parse", "--short=8", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001 - recorded, not fatal
        return "UNKNOWN"


def _row(be, lane, fixture, mode, block, induction, ref, got, payload, gsha, items):
    cmp_ = T.compare_traces(ref, got)
    row = {"backend": be.name, "lane": lane, "fixture": fixture, "mode": mode, "block": block,
           "induction_on_backend": induction, "golden_sha_match": T.sha(payload) == gsha}
    for it in items:
        row[f"item_{it}"] = cmp_.get(it, True) if (it in ref or it in got) else "n/a"
    row["all_items_match"] = all(v for k, v in cmp_.items())
    row["PASS"] = bool(row["golden_sha_match"] and row["all_items_match"])
    row["first_divergence"] = "" if row["PASS"] else (T.first_divergence(ref, got) or "golden payload differs")
    row["candidate_evaluations"] = got.get("candidate_evaluations", "")
    return row


def run(backends, blocks, lanes):
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    rows = []
    reg = DatasetRegistry(csv_cache=CACHE)
    datasets = {ds: reg.load(ds) for ds in golden.FIXTURE_DATASETS} if set(lanes) - {"drsa_domlem"} else {}
    for name in backends:
        be = get_backend(name)
        for lane in lanes:
            if lane == "drsa_domlem":
                for fx in golden.DRSA_FIXTURES:
                    rel = f"{lane}/{fx}.json"
                    ref = load(rel)["trace"]
                    gsha = json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]
                    for mode in ("strict", "fused"):
                        for b in blocks:
                            t, p = T.drsa_run(fx, be, mode, b)
                            rows.append(_row(be, lane, fx, mode, b, "YES", ref, t, p, gsha, ITEMS_DRSA))
                continue
            for ds, data in datasets.items():
                for sc in SCENARIOS:
                    fx = f"{ds.replace(':', '__', 1)}__seed01__{sc}"
                    rel = f"{lane}/{fx}.json"
                    ref = load(rel)["trace"]
                    gsha = json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]
                    if lane == "lem2":
                        t, p = T.equality_run(data, lane, sc, be, "engine")
                        ind = "YES"
                    else:
                        t, p = T.equality_run(data, lane, sc, be, "replay", ref)
                        ind = "NO (reference rules replayed; induction not ported this round)"
                    rows.append(_row(be, lane, fx, "evaluation+induction" if ind == "YES" else "evaluation", "",
                                     ind, ref, t, p, gsha, ITEMS_EQ))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", nargs="+", default=["cpu_dense", "cpu_bitset"])
    ap.add_argument("--blocks", nargs="+", type=int, default=[1, 7, 64, 1024])
    ap.add_argument("--lanes", nargs="+", default=["lem2", "prism", "ripper_style", "drsa_domlem"])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = run(a.backends, a.blocks, a.lanes)
    meta = {"engine_version": ENGINE_VERSION, "commit": commit(), "python": platform.python_version(),
            "executable": sys.prefix, "golden_version": golden.GOLDEN_VERSION}
    for r in rows:
        r.update(meta)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    n_pass = sum(r["PASS"] for r in rows)
    print(json.dumps({"rows": len(rows), "pass": n_pass, "fail": len(rows) - n_pass, **meta}))
    return 0 if n_pass == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
