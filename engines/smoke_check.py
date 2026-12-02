"""Quick parity smoke check (fixtures only): python -m engines.smoke_check [lane ...]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reference_baseline import golden

from . import trace as T
from .primitives import get_backend

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "reference_baseline" / "golden"
CACHE = str(ROOT / "reference_baseline" / "fixture_data")


def stored(rel):
    return json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]


def main(argv):
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    backends = [get_backend(b) for b in (argv[1:] or ["cpu_dense", "cpu_bitset"])]
    ok = True
    for name in golden.DRSA_FIXTURES:
        rel = f"drsa_domlem/{name}.json"
        ref_t, ref_p = T.drsa_run(name)
        res = [f"E0 {T.sha(ref_p) == stored(rel)}"]
        for be in backends:
            for mode in ("strict", "fused"):
                t, p = T.drsa_run(name, be, mode, 7)
                cmp_ = T.compare_traces(ref_t, t)
                good = T.sha(p) == stored(rel) and all(cmp_.values())
                ok &= good
                res.append(f"{be.name}/{mode} {good}" + ("" if good else f" {T.first_divergence(ref_p, p)}"))
        print(rel, *res)
    reg = DatasetRegistry(csv_cache=CACHE)
    for ds in golden.FIXTURE_DATASETS:
        data = reg.load(ds)
        for sc in SCENARIOS:
            rel = f"lem2/{ds.replace(':', '__', 1)}__seed01__{sc}.json"
            ref_t, ref_p = T.equality_run(data, "lem2", sc)
            res = [f"E0 {T.sha(ref_p) == stored(rel)}"]
            for be in backends:
                t, p = T.equality_run(data, "lem2", sc, be, "engine")
                cmp_ = T.compare_traces(ref_t, t)
                good = T.sha(p) == stored(rel) and all(cmp_.values())
                ok &= good
                bad = [k for k, v in cmp_.items() if not v]
                res.append(f"{be.name} {good}" + ("" if good else f" items={bad} {T.first_divergence(ref_t, t)}"))
            print(rel, *res)
    print("ALL_OK", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
