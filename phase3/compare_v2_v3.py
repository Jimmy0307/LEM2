"""V2 / V3 field-by-field comparison of two run directories (acceptance gate 3).

Compares, for every budget checkpoint present in both runs, the scientific content field by field:
budget identity, layout hashes, feature order, MI scores, budget features / types, and for every arm: status,
aggregate rows (every column), reducts (minus timings), meta (minus wall time), rule table, global reduct;
plus the parity verdicts and the per-row evidence parquet content. Fields that A5 adds (perf, reuse,
failure_class, parity_digest, resources, attempts) and machine-dependent timings are listed but not compared.

Arms whose STATUS differs (e.g. V2 RESOURCE_BLOCKED: TIMEOUT vs V3 OK because V3 is faster) are reported as a
change of the SUCCESS SET, separately from any difference in mathematical results: only arms that are OK in both
runs are compared for result equality.
usage: python -m phase3.compare_v2_v3 RUN_V2 RUN_V3 OUT_DIR
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

TIMING = {"seconds", "wall_seconds", "peak_rss_mb", "reduct_seconds", "lem2_seconds"}
A5_FIELDS = {"perf", "reuse", "failure_class", "parity_digest", "resources", "attempts", "counts_as_task_failure",
             "evidence_files"}
RUN_META = {"execution", "contract_sha256", "execution_version", "scientific_params_sha256", "amendment"}
BUDGET_FIELDS = ("dataset", "seed", "protocol", "ordering", "budget", "k", "budget_status", "params_sha256",
                 "prereg_version", "evidence_mode", "layout", "row_order", "full_prepared_sha256", "ordered_features",
                 "mi_train_nats", "budget_features", "continuous", "categorical", "complete", "parity_failed")


def _strip(o, drop):
    if isinstance(o, dict):
        return {k: _strip(v, drop) for k, v in sorted(o.items()) if k not in drop}
    if isinstance(o, list):
        return [_strip(v, drop) for v in o]
    return o


def _eq(a, b):
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _parquet_sha(path: Path):
    if not path.exists():
        return None
    return hashlib.sha256(pd.read_parquet(path).to_csv(index=False).encode()).hexdigest()


def compare(run2, run3):
    f2 = {Path(p).relative_to(run2).as_posix(): p for p in glob.glob(f"{run2}/checkpoints/*/*.json")}
    f3 = {Path(p).relative_to(run3).as_posix(): p for p in glob.glob(f"{run3}/checkpoints/*/*.json")}
    common = sorted(set(f2) & set(f3))
    field_rows, success_changes, mismatches = Counter(), [], []
    counts = Counter(only_v2=len(set(f2) - set(f3)), only_v3=len(set(f3) - set(f2)), common=len(common))
    for rel in common:
        compare_pair(rel, f2[rel], f3[rel], field_rows, counts, success_changes, mismatches)
    return counts, field_table(field_rows), success_changes, mismatches


def field_table(field_rows):
    table = []
    for (grp, fld, kind), n in sorted(field_rows.items()):
        if kind == "compared":
            table.append({"group": grp, "field": fld, "compared": n,
                          "different": field_rows.get((grp, fld, "different"), 0)})
    return table


def compare_budget(rel, path2, path3):
    """One budget checkpoint pair (V3.1 per-budget audit evidence); same rules as compare()."""
    field_rows, success_changes, mismatches = Counter(), [], []
    counts = Counter(only_v2=0, only_v3=0, common=1)
    compare_pair(rel, path2, path3, field_rows, counts, success_changes, mismatches)
    return counts, field_table(field_rows), success_changes, mismatches


def compare_pair(rel, path2, path3, field_rows, counts, success_changes, mismatches):
    """Field-by-field comparison of one budget checkpoint present in both runs (accumulates into the counters)."""
    a, b = json.loads(Path(path2).read_text()), json.loads(Path(path3).read_text())
    for fld in BUDGET_FIELDS:
        field_rows[("budget", fld, "compared")] += 1
        if not _eq(a.get(fld), b.get(fld)):
            field_rows[("budget", fld, "different")] += 1
            mismatches.append({"file": rel, "arm": "", "field": fld})
    pa, pb = a.get("parity", {}), b.get("parity", {})
    for pair in sorted(set(pa) | set(pb)):
        field_rows[("parity", "pass", "compared")] += 1
        if pa.get(pair, {}).get("pass") != pb.get(pair, {}).get("pass"):
            field_rows[("parity", "pass", "different")] += 1
            mismatches.append({"file": rel, "arm": pair, "field": "parity.pass"})
    for arm in sorted(set(a.get("controls", {})) | set(b.get("controls", {}))):
        ea, eb = a["controls"].get(arm), b["controls"].get(arm)
        if ea is None or eb is None:
            mismatches.append({"file": rel, "arm": arm, "field": "ARM_PRESENCE"})
            continue
        counts["arms_compared"] += 1
        if ea["status"] != eb["status"]:
            success_changes.append({"file": rel, "arm": arm, "v2_status": ea["status"], "v3_status": eb["status"]})
            counts["success_set_changes"] += 1
            continue
        if ea["status"] != "OK":
            counts["arms_same_block"] += 1
            continue
        counts["arms_ok_both"] += 1
        for fld in ("rows", "reducts", "meta", "rules", "global_reduct"):
            va, vb = _strip(ea.get(fld), TIMING), _strip(eb.get(fld), TIMING)
            if fld == "rows":
                cols = sorted({c for r in (va or []) + (vb or []) for c in r})
                for c in cols:
                    field_rows[("rows", c, "compared")] += 1
                    if [r.get(c) for r in va or []] != [r.get(c) for r in vb or []]:
                        field_rows[("rows", c, "different")] += 1
                        mismatches.append({"file": rel, "arm": arm, "field": f"rows.{c}"})
                continue
            field_rows[("arm", fld, "compared")] += 1
            if not _eq(va, vb):
                field_rows[("arm", fld, "different")] += 1
                mismatches.append({"file": rel, "arm": arm, "field": fld})
        for split in sorted(set(ea.get("evidence_files", {})) | set(eb.get("evidence_files", {}))):
            field_rows[("evidence", split, "compared")] += 1
            ha = _parquet_sha(Path(path2).parent / ea.get("evidence_files", {}).get(split, {}).get("file", "-"))
            hb = _parquet_sha(Path(path3).parent / eb.get("evidence_files", {}).get(split, {}).get("file", "-"))
            if ha is None or ha != hb:
                field_rows[("evidence", split, "different")] += 1
                mismatches.append({"file": rel, "arm": arm, "field": f"evidence.{split}"})


def main(run2, run3, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    counts, table, succ, mism = compare(run2, run3)
    for name, rows, cols in (("V2_V3_FIELD_COMPARISON.csv", table, ["group", "field", "compared", "different"]),
                             ("V2_V3_SUCCESS_SET_CHANGES.csv", succ, ["file", "arm", "v2_status", "v3_status"]),
                             ("V2_V3_MISMATCHES.csv", mism, ["file", "arm", "field"])):
        with open(out / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    rec = {"run_v2": str(run2), "run_v3": str(run3), **counts,
           "fields_compared": sum(r["compared"] for r in table), "field_differences": sum(r["different"] for r in table),
           "mismatch_rows": len(mism),
           "status": "IDENTICAL_ON_COMMON_SUCCESS_SET" if not mism and counts["common"] else "DIFFERENT"}
    (out / "V2_V3_SUMMARY.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))
    return int(rec["status"] != "IDENTICAL_ON_COMMON_SUCCESS_SET")


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
