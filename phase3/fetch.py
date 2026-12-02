"""FETCH stage (the only networked stage): download, verify raw SHA, build the fixed full-feature cohort, cache it.

  python -m phase3.fetch --manifest DATASET50_MANIFEST.csv --cache /out/cache [--registry-out /out/FEATURE_BUDGET_REGISTRY.csv]

Cache entry = <cache>/prepared/<dataset>.pkl (FullSource) + .json {full_prepared_sha256, raw_sha256}. The COMPUTE
stage (network none) loads only verified cache entries (phase3.loader.load_cached). A SOURCE_MISMATCH is recorded
and the dataset is not cached; the replacement follows selection rule R8 (DATASET50_RESERVE.csv), never results.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import pickle
from pathlib import Path

from .f6check import registry_row
from .loader import load_full


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--registry-out", default="")
    a = ap.parse_args(argv)
    datasets = [r["dataset"] for r in csv.DictReader(open(a.manifest, encoding="utf-8"))]
    prep = Path(a.cache) / "prepared"
    prep.mkdir(parents=True, exist_ok=True)
    rows = []
    for d in datasets:
        stem = d.replace(":", "__", 1)
        if (prep / f"{stem}.json").exists():
            rows.append({"dataset": d, "fetch_status": "CACHED"})
            continue
        try:
            full = load_full(d, str(Path(a.cache) / "openml"))
        except Exception as exc:
            rows.append({"dataset": d, "fetch_status": f"{type(exc).__name__}: {exc}"[:300]})
            continue
        with open(prep / f"{stem}.pkl", "wb") as fh:
            pickle.dump(full, fh, protocol=5)
        (prep / f"{stem}.json").write_text(json.dumps({"full_prepared_sha256": full.full_prepared_sha256,
                                                       "raw_sha256": full.raw_sha256,
                                                       "pickle_sha256": hashlib.sha256((prep / f"{stem}.pkl").read_bytes()).hexdigest(),
                                                       **full.notes}))
        rows.append({"dataset": d, "fetch_status": "OK", "full_features": len(full.features), "rows": len(full.frame)})
    if a.registry_out:
        reg = [registry_row(r["dataset"], use_registry=False) for r in rows if r["fetch_status"] in ("OK", "CACHED")]
        fields = list(dict.fromkeys(k for r in reg for k in r))
        with open(a.registry_out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(reg)
    print(json.dumps(rows, indent=1))
    return int(any(r["fetch_status"] not in ("OK", "CACHED") for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
