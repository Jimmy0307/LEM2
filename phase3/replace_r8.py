"""Selection rule R8 (amendment A1, recorded before any formal run): replace a DATASET50 member whose source is
unavailable, SHA-mismatched, or whose PHASE3_FULL_V1 fixed cohort is infeasible (fewer than 2 classes with >= 10 rows).
Candidates: reserves of the same bin and cell in reserve order, then the same bin; family cap 2 still applies;
each candidate must itself load feasibly. Never uses any model result.
usage: python -m phase3.replace_r8 DOCS_DIR DATASET REASON
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from .loader import load_full


def main(docs, dataset, reason):
    docs = Path(docs)
    man = list(csv.DictReader(open(docs / "DATASET50_MANIFEST.csv", encoding="utf-8")))
    res = list(csv.DictReader(open(docs / "DATASET50_RESERVE.csv", encoding="utf-8")))
    old = next(r for r in man if r["dataset"] == dataset)
    fam = Counter(r["family_key"] for r in man if r["dataset"] != dataset)
    pool = sorted((r for r in res if r["feature_bin"] == old["feature_bin"]), key=lambda r: int(r["reserve_rank"]))
    ordered = [r for r in pool if r["selection_cell"] == old["selection_cell"]] + \
              [r for r in pool if r["selection_cell"] != old["selection_cell"]]
    tried = []
    for cand in ordered:
        if fam[cand["family_key"]] >= 2:
            tried.append({"candidate": cand["dataset"], "result": "SKIP_FAMILY_CAP"})
            continue
        try:
            full = load_full(cand["dataset"])
            tried.append({"candidate": cand["dataset"], "result": f"FEASIBLE rows={len(full.frame)} features={len(full.features)}"})
            break
        except Exception as exc:
            tried.append({"candidate": cand["dataset"], "result": f"INFEASIBLE {type(exc).__name__}: {exc}"[:200]})
    else:
        raise SystemExit("no feasible reserve")
    new = {**{k: cand.get(k, "") for k in old}, "selection_rank": old["selection_rank"], "selection_pass": "R8_REPLACEMENT"}
    man = [new if r["dataset"] == dataset else r for r in man]
    with open(docs / "DATASET50_MANIFEST.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(old))
        w.writeheader()
        w.writerows(man)
    log = docs / "DATASET50_REPLACEMENT_LOG.json"
    hist = json.loads(log.read_text()) if log.exists() else []
    hist.append({"rule": "R8 (amendment A1)", "replaced": dataset, "reason": reason, "replacement": cand["dataset"],
                 "same_cell": cand["selection_cell"] == old["selection_cell"], "candidates_tried": tried})
    log.write_text(json.dumps(hist, indent=1, ensure_ascii=False))
    print(json.dumps(hist[-1], indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
