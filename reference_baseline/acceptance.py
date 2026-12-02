"""CPU baseline acceptance summary (read-only over golden fixtures + frozen V1 checkpoints).

1. LEM2 golden vs the frozen V1 main run (expanded_188_42seeds, NESTED_64_16_20, seed 1): every
   (dataset, scenario, variant, policy) test accuracy / BA, rule count, coverage, conflict must be identical.
2. Per-lane metric summary of every golden fixture -> GOLDEN_SUMMARY.csv.
3. GOLDEN_MANIFEST.json: fixture -> payload_sha256 + file sha256 + environment.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
GOLDEN = ROOT / "golden"
# frozen V1 main-run checkpoints (expanded_188_42seeds/checkpoints); configurable, read-only
MAIN = Path(os.environ.get("LEM2_V1_CHECKPOINTS", "expanded_188_42seeds/checkpoints"))


def lem2_vs_v1():
    rows = []
    for f in sorted((GOLDEN / "lem2").glob("*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))["payload"]
        ident = g["identity"]
        ck = MAIN / ident["dataset"].replace(":", "__", 1) / f"seed01__{ident['scenario']}.json"
        if not ck.exists():
            rows.append({"fixture": f.name, "status": "NO_V1_CHECKPOINT"})
            continue
        v1 = json.loads(ck.read_text())["rows"]
        test = [r for r in v1 if r.get("split", "test") == "test" and "test_rows" in r]
        for r in test:
            key = f"{r['rule_variant']}|{r['selection_policy']}"
            gm = g["metrics"].get(key)
            vm = g["metrics"][r["rule_variant"]]
            same = (gm is not None and abs(gm["accuracy_pct"] - r["accuracy_pct"]) < 1e-9
                    and abs(gm["balanced_accuracy_pct"] - r["balanced_accuracy_pct"]) < 1e-9
                    and abs(vm["coverage_pct"] - r["test_coverage_pct"]) < 1e-9
                    and abs(vm["conflict_rate_pct"] - r["conflict_rate_pct"]) < 1e-9
                    and len(g["union_rules"]) == r["rule_count"])
            rows.append({"fixture": f.name, "key": key, "golden_acc": gm and gm["accuracy_pct"],
                         "v1_acc": r["accuracy_pct"], "golden_rules": len(g["union_rules"]),
                         "v1_rules": r["rule_count"], "identical": bool(same)})
    return pd.DataFrame(rows)


def summary():
    out = []
    for f in sorted(GOLDEN.glob("*/*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))["payload"]
        lane = f.parent.name
        if lane == "drsa_domlem":
            m = g["metrics"]
            out.append({"lane": lane, "fixture": f.stem, "rules": len(g["rules"]), **{k: v for k, v in m.items() if k != "rows"},
                        "test_rows": m["rows"]})
        elif lane == "ripperk_wittgenstein":
            out.append({"lane": lane, "fixture": f.stem, "rules": len(g["ordered_rules"]), "test_rows": len(g["predictions"]),
                        "native_accuracy_pct": g["accuracy_pct"], "native_ba_pct": g["balanced_accuracy_pct"],
                        "default_rows": g["default_rows"]})
        else:
            m = g["metrics"]
            row = {"lane": lane, "fixture": f.stem, "rules": len(g["union_rules"]), "test_rows": len(g["test_row_ids"]),
                   "coverage_pct": m["A_ALL_RULES"]["coverage_pct"], "conflict_pct": m["A_ALL_RULES"]["conflict_rate_pct"],
                   "acc_STANDARD_VOTING_A": m["A_ALL_RULES|STANDARD_VOTING"]["accuracy_pct"],
                   "acc_FIRST_MATCH_A": m["A_ALL_RULES|FIRST_MATCH"]["accuracy_pct"]}
            if "native_ordered" in g:
                row["native_accuracy_pct"] = g["native_ordered"]["accuracy_pct"]
                row["default_rows"] = g["native_ordered"]["default_rows"]
            out.append(row)
    return pd.DataFrame(out)


def manifest():
    items = {}
    for f in sorted(GOLDEN.glob("*/*.json")):
        j = json.loads(f.read_text(encoding="utf-8"))
        items[f"{f.parent.name}/{f.name}"] = {"payload_sha256": j["payload_sha256"],
                                              "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                                              "environment": j["environment"]}
    data = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((ROOT / "fixture_data").glob("*"))}
    return {"golden_version": "cpu-reference-golden-v1-20261202", "fixtures": items, "fixture_data_sha256": data,
            "drsa_paper_baseline_sha256": hashlib.sha256((ROOT / "drsa" / "domlem_paper_baseline.py").read_bytes()).hexdigest()}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    cmp_ = lem2_vs_v1()
    cmp_.to_csv(out / "LEM2_GOLDEN_VS_V1.csv", index=False)
    s = summary()
    s.round(4).to_csv(out / "GOLDEN_SUMMARY.csv", index=False)
    (ROOT / "GOLDEN_MANIFEST.json").write_text(json.dumps(manifest(), indent=1, sort_keys=True), encoding="utf-8")
    print("LEM2 vs V1:", len(cmp_), "comparisons;", int(cmp_.get("identical", pd.Series(dtype=bool)).sum()), "identical;",
          "missing checkpoints:", int((cmp_.get("status") == "NO_V1_CHECKPOINT").sum()) if "status" in cmp_ else 0)
    pd.set_option("display.width", 250)
    print(s.round(2).to_string(index=False))
