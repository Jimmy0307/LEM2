"""Tables of the real-data scaling benchmark (phase3.bench_scale). Engineering evidence only.

  python -m phase3.bench_scale_report OUT DEST

Writes DEST/REAL_DATA_SCALING_BENCHMARK.csv, V2_V3_PERFORMANCE_COMPARISON.csv, SCIENTIFIC_PARITY_REPORT.csv and
MEMORY_SCALING_TABLE.md. A censored unit never gets a point speedup: only `speedup_lower_bound` (censored V2 wall /
completed V3 wall), because the censored runtime is unknown.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from .bench_scale import PROTOCOL, _write_csv
from .compare_v2_v3 import TIMING, _eq, _strip
from .config import PRIMARY_POLICY

ARM_FIELDS = ("rows", "reducts", "meta", "rules", "global_reduct")


def _latest(out: Path):
    rows = {}
    p = out / "e2e_results.jsonl"
    for line in (p.read_text().splitlines() if p.exists() else []):
        r = json.loads(line)
        rows[(r["sample"], r["k"], r["version"])] = r
    return rows


def _ckpt(out, version, sample, k):
    p = out / "e2e" / version / "checkpoints" / sample.replace(":", "__") / f"seed01__{PROTOCOL}__SOURCE__F{k}.json"
    return json.loads(p.read_text()) if p.exists() else None


def _test_row(entry):
    for r in entry.get("rows") or []:
        if r.get("split") == "test" and r.get("rule_variant") == "A_ALL_RULES" and r.get("selection_policy") == PRIMARY_POLICY:
            return r
    return {}


def _reduct_stats(perf):
    st = [d for v in (perf or {}).values() if isinstance(v, list) for d in v if isinstance(d, dict) and "subsets_evaluated" in d]
    if not st:
        return {}
    rows, pats = sum(d["n_rows"] for d in st), sum(d["n_patterns"] for d in st)
    return {"exact_searches": len(st), "compression_ratio": round(rows / pats, 3) if pats else None,
            "exact_subsets_evaluated": sum(d["subsets_evaluated"] for d in st),
            "frozen_subsets_equivalent": sum(d["frozen_subsets"] for d in st),
            "pruned_subsets": sum(d["pruned_subsets"] for d in st), "pos_queries": sum(d["pos_queries"] for d in st)}


def _cache(perf):
    hits = sum(v for k, v in (perf or {}).items() if isinstance(v, (int, float)) and k.endswith(("_hits", "_reused")))
    miss = sum(v for k, v in (perf or {}).items() if isinstance(v, (int, float)) and k.endswith(("_misses", "_conversions")))
    return {"cache_hits": hits, "cache_misses": miss}


def arm_metrics(entry, version):
    t = _test_row(entry)
    covered = (t.get("eval_rows", 0) - t.get("n_no_rule", 0)) if t else 0
    res = entry.get("resources") or {}
    red = entry.get("reducts") or {}
    m = {"arm_status": entry.get("status"), "arm_wall_seconds": round(entry.get("seconds", 0.0), 3),
         "arm_cpu_seconds": res.get("cpu_seconds"),
         "arm_peak_rss_mb": res.get("arm_peak_rss_mb", entry.get("peak_rss_mb")),
         "arm_rss_scope": "ARM_HWM_RESET" if res.get("hwm_reset") else "PROCESS_CUMULATIVE",
         "rule_count": (entry.get("meta") or {}).get("rule_count"),
         "reduct_sizes": json.dumps({c: v.get("size") for c, v in red.items()}),
         "reduct_candidates": json.dumps({c: v.get("candidates") for c, v in red.items()}),
         "test_accuracy_pct": t.get("accuracy_pct"), "test_coverage_pct": t.get("coverage_pct"),
         "test_conflict_rate_pct": t.get("conflict_rate_pct"),
         "test_candidate_coverage_pct": t.get("candidate_coverage_pct"),
         "test_candidate_recall_covered_only_pct": (round(100.0 * t["cand_hit_covered"] / covered, 4)
                                                    if t and covered else None)}
    if version == "v3":
        m.update(_reduct_stats(entry.get("perf")))
        m.update(_cache(entry.get("perf")))
        m["arm_attempts"] = len(entry.get("attempts") or [])
    return m


def build(out: Path, dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    runs = _latest(out)
    bench, comp, parity = [], [], []
    keys = sorted({(s, k) for s, k, _ in runs}, key=lambda x: (x[0].rsplit("_n", 1)[0], int(x[0].rsplit("_n", 1)[1]), x[1]))
    for sample, k in keys:
        per = {}
        for v in ("v2", "v3"):
            r = runs.get((sample, k, v))
            if r is None:
                continue
            c = _ckpt(out, v, sample, k) if r.get("outcome") == "OK" else None
            per[v] = (r, c)
            child = r.get("child") or {}
            base = {"benchmark": "E2E_BUDGET_JOB", "sample": sample, "source_dataset": r["source_dataset"],
                    "rows": r["rows"], "k": k, "version": v, "arm": "ALL", "outcome": r["outcome"],
                    "censor_reason": r.get("censor_reason"), "process_wall_seconds": r.get("wall_seconds"),
                    "process_cpu_seconds": r.get("cpu_seconds"), "process_peak_rss_mb": r.get("peak_rss_mb"),
                    "budget_seconds": child.get("budget_seconds"),
                    "checkpoint_integrity": _integrity(v, child, c),
                    "oom_or_timeout": _oom_timeout(r, c)}
            bench.append(base)
            for arm, e in (c or {}).get("controls", {}).items():
                bench.append({**{x: base[x] for x in ("benchmark", "sample", "source_dataset", "rows", "k", "version")},
                              "benchmark": "E2E_ARM", "arm": arm, "outcome": "OK" if e.get("status") == "OK" else "ARM_BLOCKED",
                              **arm_metrics(e, v)})
            for pair, pr in (c or {}).get("parity", {}).items():
                parity.append({"check": f"WITHIN_{v.upper()}_{pair}", "sample": sample, "k": k, "arm": pair,
                               "result": {True: "PASS", False: "FAIL", None: "NOT_EVALUATED"}[pr.get("pass")],
                               "detail": pr.get("reason", "")})
        comp.append(_compare_row("E2E_BUDGET_JOB", sample, k, "ALL", per))
        if all(v in per and per[v][1] for v in ("v2", "v3")):
            a, b = per["v2"][1], per["v3"][1]
            for arm in sorted(set(a["controls"]) | set(b["controls"])):
                ea, eb = a["controls"].get(arm, {}), b["controls"].get(arm, {})
                comp.append({"benchmark": "E2E_ARM", "sample": sample, "k": k, "arm": arm,
                             "v2_status": ea.get("status"), "v3_status": eb.get("status"),
                             "v2_wall_seconds": round(ea.get("seconds", 0), 3), "v3_wall_seconds": round(eb.get("seconds", 0), 3),
                             "speedup": (round(ea["seconds"] / max(eb["seconds"], 1e-6), 2)
                                         if ea.get("status") == eb.get("status") == "OK" else None),
                             "v3_arm_peak_rss_mb": (eb.get("resources") or {}).get("arm_peak_rss_mb")})
                parity.append(_field_parity(sample, k, arm, ea, eb))
            for fld in ("layout", "row_order", "full_prepared_sha256", "ordered_features", "budget_features",
                        "continuous", "categorical"):
                parity.append({"check": "V2_VS_V3_BUDGET_FIELD", "sample": sample, "k": k, "arm": fld,
                               "result": "IDENTICAL" if _eq(a.get(fld), b.get(fld)) else "DIFFERENT"})
    uniq = {}
    for p in sorted(out.glob("PRIMITIVE_*.csv"), key=lambda q: q.stat().st_mtime):
        for r in csv.DictReader(open(p)):              # one row per unit; a measured row beats NOT_RUN
            key = (r["sample"], r.get("k"), r["algo"])
            if key not in uniq or uniq[key].get("outcome") == "NOT_RUN_AFTER_CENSOR":
                uniq[key] = r
    prim = list(uniq.values())
    prim.sort(key=lambda r: (r["source_dataset"] or "", int(r["rows"]), int(r.get("k") or 0), r["algo"]))
    for r in prim:
        bench.append({"benchmark": "PRIMITIVE_" + ("EXACT_REDUCT" if "exact" in r["algo"] else
                                                   "GREEDY_REDUCT" if "greedy" in r["algo"] else "PREP"), **r})
    _prim_compare(prim, comp, parity)
    _write_csv(dest / "REAL_DATA_SCALING_BENCHMARK.csv", bench)
    _write_csv(dest / "V2_V3_PERFORMANCE_COMPARISON.csv", comp)
    _write_csv(dest / "SCIENTIFIC_PARITY_REPORT.csv", parity)
    (dest / "MEMORY_SCALING_TABLE.md").write_text(_memory_table(bench), encoding="utf-8")
    bad = [p for p in parity if p["result"] in ("FAIL", "DIFFERENT")]
    print(json.dumps({"bench_rows": len(bench), "comparison_rows": len(comp), "parity_rows": len(parity),
                      "parity_failures": len(bad)}))
    return int(bool(bad))


def _integrity(v, child, c):
    if c is None:
        return "NO_CHECKPOINT"
    ok = bool(child.get("checkpoint_roundtrip")) and c.get("complete") is True
    if v == "v3":
        ok = ok and child.get("resume_identical") is True and child.get("arm_files") == len(c.get("controls", {}))
        return ("OK (roundtrip, %d arm files, resume identical, resume %.3fs)" % (child.get("arm_files", 0), child.get("resume_seconds", 0))
                if ok else "FAIL")
    return "OK (roundtrip)" if ok else "FAIL"


def _oom_timeout(r, c):
    if r["outcome"] != "OK":
        return r["outcome"]
    blocked = [f"{a}:{e['status']}" for a, e in (c or {}).get("controls", {}).items() if e.get("status") != "OK"]
    return ";".join(blocked) or "NONE"


def _compare_row(bench, sample, k, arm, per):
    r2, r3 = (per.get(v, (None, None))[0] for v in ("v2", "v3"))
    row = {"benchmark": bench, "sample": sample, "k": k, "arm": arm,
           "v2_outcome": r2 and r2["outcome"], "v3_outcome": r3 and r3["outcome"],
           "v2_wall_seconds": r2 and r2.get("wall_seconds"), "v3_wall_seconds": r3 and r3.get("wall_seconds"),
           "v2_cpu_seconds": r2 and r2.get("cpu_seconds"), "v3_cpu_seconds": r3 and r3.get("cpu_seconds"),
           "v2_peak_rss_mb": r2 and r2.get("peak_rss_mb"), "v3_peak_rss_mb": r3 and r3.get("peak_rss_mb")}
    v3_ok = r3 and r3["outcome"] == "OK" and not r3.get("censor_reason")
    if r2 and r2["outcome"] == "NOT_RUN_AFTER_CENSOR":
        row["v2_censored"] = "NOT_RUN_AFTER_CENSOR (censored at a smaller size)"
    elif r2 and r2["outcome"] == "ERROR":
        row["v2_censored"] = "V2_ERROR (no runtime information; no speedup or bound)"
    elif r2 and v3_ok:
        ratio = round(r2["wall_seconds"] / max(r3["wall_seconds"], 1e-6), 2)
        if r2.get("censor_reason"):              # wall / RSS / host cap, external kill, or an arm hit its timeout
            row["speedup_lower_bound"] = ratio
            row["v2_censored"] = r2["censor_reason"]
        else:
            row["speedup"] = ratio
            b2, b3 = (r.get("child", {}).get("budget_seconds") for r in (r2, r3))
            row["budget_speedup"] = round(b2 / max(b3, 1e-6), 2) if b2 and b3 else None
            row["cpu_speedup"] = round(r2["cpu_seconds"] / max(r3["cpu_seconds"], 1e-6), 2)
            row["rss_ratio_v2_over_v3"] = round(r2["peak_rss_mb"] / max(r3["peak_rss_mb"], 1e-6), 2)
    return row


def _field_parity(sample, k, arm, ea, eb):
    if ea.get("status") != eb.get("status"):
        return {"check": "V2_VS_V3_ARM", "sample": sample, "k": k, "arm": arm, "result": "SUCCESS_SET_CHANGE",
                "detail": f"v2={ea.get('status')} v3={eb.get('status')}"}
    if ea.get("status") != "OK":
        return {"check": "V2_VS_V3_ARM", "sample": sample, "k": k, "arm": arm, "result": "BOTH_BLOCKED",
                "detail": ea.get("status")}
    diff = [f for f in ARM_FIELDS if not _eq(_strip(ea.get(f), TIMING), _strip(eb.get(f), TIMING))]
    return {"check": "V2_VS_V3_ARM", "sample": sample, "k": k, "arm": arm,
            "result": "DIFFERENT" if diff else "IDENTICAL", "detail": ",".join(diff) or "rows,reducts,meta,rules,global_reduct"}


def _prim_compare(prim, comp, parity):
    by = {(r["sample"], r["k"], r["algo"]): r for r in prim if r.get("algo") != "PREP"}
    for (sample, k, algo), r in sorted(by.items()):
        if not algo.startswith("v3_"):
            continue
        f = by.get((sample, k, algo.replace("v3_", "frozen_")), {})
        kind = "EXACT" if "exact" in algo else "GREEDY"
        comp.append({"benchmark": f"PRIMITIVE_{kind}_REDUCT", "sample": sample, "k": k, "arm": "central_train",
                     "v2_outcome": f.get("outcome"), "v3_outcome": r.get("outcome"),
                     "v2_wall_seconds": f.get("inner_wall_seconds") or f.get("wall_seconds"),
                     "v3_wall_seconds": r.get("inner_wall_seconds") or r.get("wall_seconds"),
                     "v2_peak_rss_mb": f.get("peak_rss_mb"), "v3_peak_rss_mb": r.get("peak_rss_mb"),
                     "speedup": r.get("speedup_wall") or None, "speedup_lower_bound": r.get("speedup_wall_lower_bound") or None,
                     "v2_censored": f.get("outcome") if str(f.get("outcome", "")).startswith(("CENSORED", "NOT_RUN")) else None})
        pv = r.get("parity_vs_frozen")
        parity.append({"check": f"PRIMITIVE_{kind}_VS_FROZEN", "sample": sample, "k": k, "arm": "central_train",
                       "result": {"True": "IDENTICAL", "False": "DIFFERENT"}.get(pv, pv or "NOT_EVALUATED"),
                       "detail": "selected + candidate_reducts sha" if kind == "EXACT" else "selected + POS queries"})


def _memory_table(bench):
    lines = ["| benchmark | dataset | k | rows | version | outcome | peak RSS (MB) | wall (s) |", "|---|---|---|---|---|---|---|---|"]
    for r in bench:
        if r["benchmark"] == "E2E_BUDGET_JOB" or (r["benchmark"].startswith("PRIMITIVE") and r.get("algo") != "PREP"):
            ver = r.get("version") or r.get("algo")
            lines.append(f"| {r['benchmark']} | {r.get('source_dataset')} | {r.get('k')} | {r.get('rows')} | {ver} | "
                         f"{r.get('outcome')} | {r.get('process_peak_rss_mb') or r.get('peak_rss_mb')} | "
                         f"{r.get('process_wall_seconds') or r.get('wall_seconds')} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(build(Path(sys.argv[1]), Path(sys.argv[2])))
