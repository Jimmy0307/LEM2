"""V3.1 computational-budget registry for the frozen DATASET50 manifest (P4). Engineering planning only.

Every pilot arm unit (dataset, ordering, budget, arm) of one task (seed, protocol) is classified by its evidence:
  MEASURED         the unit ran on the FULL dataset (any measured source) and finished (OK or design cap)
  RIGHT_CENSORED   the unit was stopped by a timeout / wall cap: its cost is only bounded below (>= the cap reached)
  ESTIMATED        not run, but the same (budget, arm) was measured on the same full dataset under another feature
                   ordering (same k, different feature subset): the median of those runs, with min / max as its range
  DESIGN_CAP       exact reduct over more than MAX_EXACT_FEATURES attributes: never attempted (zero cost, by design)
  UNKNOWN          no full-data evidence. Bounded only by the frozen arm timeout: 0 <= cost <= arm_timeout_seconds.
Subsample measurements (the scaling benchmark) are reported as context but never turned into full-data costs, and
nothing is extrapolated across datasets or from small to large datasets.

Per dataset and task: lower bound (measured + censored caps + estimated minima; unknown = 0), point (only when no unit
is unknown or censored), and the hard ceiling (every unit capped by the remote arm timeout, which the contract
enforces). Pilot totals multiply by the stage's tasks per dataset (seeds x protocols). Scheduling scenarios replay
the contract's admission rules (workers, memory budget, tier reservations and caps) on budget-level jobs.

usage: python -m phase3.cost_registry DEST --manifest M --contract C [--run LABEL=DIR ...] [--bench-manifest CSV
       --bench-results JSONL --bench-run LABEL=DIR ...] [--prepared-cache DIR ...]
LABEL names the source and its hardware, e.g. LOCAL_V3_PROBE, REMOTE_V3_AUDIT, REMOTE_V2_PILOT (V2 arm times are a
different implementation: reported in their own columns, never mixed into V3 costs).
"""
from __future__ import annotations

import argparse
import csv
import heapq
import json
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

from . import config as C
from .orderings import budgets_for

EXACT = {a for a, s in C.CONTROLS.items() if s["reduct"].startswith("EXACT")}


def _ds_from_dir(name: str) -> str:
    return name.replace("__", ":", 1)


def _arm_rec(label, ds, stem_parts, arm, entry, full_data=True):
    seed, proto, ordering, budget = stem_parts
    status = entry.get("status", "")
    return {"source": label, "dataset": ds, "seed": seed, "protocol": proto, "ordering": ordering, "budget": budget,
            "arm": arm, "seconds": float(entry.get("seconds") or 0.0), "status": status,
            "censored": "TIMEOUT>" in status, "design_cap": "NOT_ATTEMPTED" in status,
            "peak_rss_mb": entry.get("peak_rss_mb"), "full_data": full_data}


def read_run(label: str, run: Path, ds_map=None) -> list:
    """Arm measurements from a runner / scheduler run directory (V3 arm files and V2 or V3 budget checkpoints)."""
    seen, out = set(), []
    for p in sorted(run.glob("checkpoints/*/arms/*.json")):
        if p.name.endswith(".attempts.json"):
            continue
        parts = p.stem.split("__")
        ds, full = (ds_map or {}).get(p.parent.parent.name, (_ds_from_dir(p.parent.parent.name), True))
        rec = _arm_rec(label, ds, parts[:4], parts[4], json.loads(p.read_text())["entry"], full)
        seen.add((p.parent.parent.name, p.stem))
        out.append(rec)
    for p in sorted(run.glob("checkpoints/*/*.json")):
        b = json.loads(p.read_text())
        ds, full = (ds_map or {}).get(p.parent.name, (b.get("dataset") or _ds_from_dir(p.parent.name), True))
        for arm, e in sorted(b.get("controls", {}).items()):
            if (p.parent.name, f"{p.stem}__{arm}") in seen:
                continue
            out.append(_arm_rec(label, ds, p.stem.split("__")[:4], arm, e, full))
    return out


def bench_map(manifest_csv: Path, frozen_rows: dict) -> dict:
    """BENCH sample dir name -> (source dataset, is_full_data)."""
    m = {}
    for r in csv.DictReader(open(manifest_csv, encoding="utf-8")):
        src = r["source_dataset"]
        m[r["sample"].replace(":", "__", 1)] = (src, int(r["rows"]) >= int(frozen_rows.get(src, 10 ** 12)))
    return m


def bench_censors(results_jsonl: Path, bmap: dict) -> list:
    """Budget-level lower bounds from capped scaling-benchmark units (V3 lane only)."""
    out = []
    for line in results_jsonl.read_text().splitlines():
        r = json.loads(line)
        if r.get("version") != "v3" or not str(r.get("outcome", "")).startswith("CENSORED"):
            continue
        src, full = bmap.get(r["sample"].replace(":", "__", 1), (None, False))
        out.append({"dataset": src, "full_data": full, "budget": f"F{r['k']}", "ordering": "SOURCE", "rows": r["rows"],
                    "lower_bound_seconds": r.get("wall_seconds"), "outcome": r["outcome"]})
    return out


def units_for(nfeat: int, orderings) -> list:
    """(ordering, budget, k, arm, design_cap) of one task."""
    out = []
    for o in orderings:
        for lab, k, status in budgets_for(nfeat):
            if status != "APPLICABLE":
                continue
            for arm in C.CONTROLS_BY_ORDERING[o]:
                out.append((o, lab, k, arm, arm in EXACT and k > C.MAX_EXACT_FEATURES))
    return out


def classify(units, recs, cap: float) -> list:
    """Per-unit evidence class and (low, point, high) seconds for one task of one dataset."""
    by_unit, by_ba = defaultdict(list), defaultdict(list)
    for r in recs:
        if not r["full_data"] or r["source"].upper().startswith(("REMOTE_V2", "LOCAL_V2")):
            continue                                            # V2 times and subsamples are context only
        by_unit[(r["ordering"], r["budget"], r["arm"])].append(r)
        if not r["censored"]:
            by_ba[(r["budget"], r["arm"])].append(r["seconds"])
    rows = []
    for o, lab, k, arm, design_cap in units:
        rs = by_unit.get((o, lab, arm), [])
        ok = [r["seconds"] for r in rs if not r["censored"]]
        cen = [r["seconds"] for r in rs if r["censored"]]
        if design_cap:
            cls, lo, pt, hi = "DESIGN_CAP", 0.0, 0.0, 0.0
        elif ok:
            cls, lo, pt, hi = "MEASURED", min(ok), st.median(ok), min(cap, max(ok))
        elif cen:
            cls, lo, pt, hi = "RIGHT_CENSORED", max(cen), None, cap
        elif by_ba.get((lab, arm)):
            v = by_ba[(lab, arm)]
            cls, lo, pt, hi = "ESTIMATED", min(v), st.median(v), min(cap, max(v))
        else:
            cls, lo, pt, hi = "UNKNOWN", 0.0, None, cap
        rows.append({"ordering": o, "budget": lab, "k": k, "arm": arm, "class": cls, "low": lo, "point": pt, "high": hi,
                     "n_obs": len(rs)})
    return rows


def dataset_class(unit_rows) -> str:
    cls = {u["class"] for u in unit_rows} - {"DESIGN_CAP"}
    if not cls:
        return "DESIGN_CAP_ONLY"
    if cls == {"UNKNOWN"}:
        return "UNKNOWN"
    if "RIGHT_CENSORED" in cls:
        return "RIGHT_CENSORED"
    if "UNKNOWN" in cls:
        return "PARTIAL_UNKNOWN"
    if "ESTIMATED" in cls:
        return "MEASURED_AND_ESTIMATED"
    return "MEASURED"


def task_jobs(d, rows, nfeat, unit_rows, stage, sched):
    """One task's jobs exactly as phase3.scheduler.build_jobs groups them: job unit by the FULL-width tier
    (contract job_unit_by_tier), tier and reservation per job width, cost key rows x (k + 2)."""
    from .scheduler import job_groups
    labels = budgets_for(nfeat)
    full_tier, _ = tier(rows, nfeat, sched)
    unit = sched.get("job_unit_by_tier", {}).get(full_tier, sched.get("job_unit", "budget"))
    by = defaultdict(list)
    for u in unit_rows:
        by[(u["ordering"], u["budget"])].append(u)
    out = []
    for ords, buds, k in job_groups(unit, stage["orderings"], labels, nfeat):
        us = [u for o in ords for b in buds for u in by.get((o, b), [])]
        name, res = tier(rows, k, sched)
        out.append({"jid": f"{d}|{'+'.join(ords)}|{'+'.join(buds)}", "tier": name, "res": res, "cells": rows * (k + 2),
                    "unit": unit, "low": sum(u["low"] for u in us), "high": sum(u["high"] for u in us),
                    "point": sum(u["high"] if u["point"] is None else u["point"] for u in us)})
    return out


def tier(rows, k, sched):
    from .scheduler import tier_for
    return tier_for(rows, k, "", sched)


def order_jobs(jobs, order, sched):
    rank = {t["name"]: i for i, t in enumerate(sched["memory_tiers"])}
    if order == "cost_desc":                                     # scheduler cost key, not the measured seconds
        return sorted(jobs, key=lambda j: (-j["cells"], j["jid"]))
    return sorted(jobs, key=lambda j: (rank[j["tier"]], j["cells"], j["jid"]))       # light_first (contract)


def simulate(jobs, workers, budget_gib, caps, order, sched):
    """Replays phase3.scheduler admission on the ordered queue: a job starts when a worker is free, the summed
    reservations stay within the memory budget and its tier is below the tier cap. Returns makespan seconds.
    Durations are scenario inputs (bounds), never measured makespans."""
    queue = order_jobs(jobs, order, sched)
    t, running, reserved, per_tier, end = 0.0, [], 0.0, defaultdict(int), 0.0
    while queue or running:
        i = 0
        while i < len(queue) and len(running) < workers:
            j = queue[i]
            if reserved + j["res"] <= budget_gib + 1e-9 and (caps.get(j["tier"]) is None or
                                                           per_tier[j["tier"]] < caps[j["tier"]]):
                heapq.heappush(running, (t + j["seconds"], j["jid"], j["res"], j["tier"]))
                reserved += j["res"]
                per_tier[j["tier"]] += 1
                queue.pop(i)
                continue
            i += 1
        if not running:
            raise ValueError("a job does not fit the memory budget")
        fin = heapq.heappop(running)
        reserved -= fin[2]
        per_tier[fin[3]] -= 1
        t = end = fin[0]
    return end


def build(manifest, contract, recs, censors, frozen_rows):
    sched, stage = contract["scheduler"], contract["stages"]["pilot"]
    cap = float(contract["limits"]["arm_timeout_seconds"])
    tasks = len(stage["seeds"]) * len(stage["protocols"])
    by_ds = defaultdict(list)
    for r in recs:
        by_ds[r["dataset"]].append(r)
    reg, unit_out, jobs = [], [], {"low": [], "point": [], "high": []}
    for m in manifest:
        d, rows, nfeat = m["dataset"], int(float(m["used_rows_frozen"])), int(m["full_features"])
        units = units_for(nfeat, stage["orderings"])
        ur = classify(units, by_ds.get(d, []), cap)
        for u in ur:
            unit_out.append({"dataset": d, **u})
        low = sum(u["low"] for u in ur)
        high = sum(u["high"] for u in ur)
        has_pt = all(u["point"] is not None for u in ur)
        pt = sum(u["point"] for u in ur) if has_pt else None
        v2 = [r for r in by_ds.get(d, []) if r["source"].upper().startswith(("REMOTE_V2", "LOCAL_V2")) and r["full_data"]]
        subs = [r for r in by_ds.get(d, []) if not r["full_data"]]
        cen = [c for c in censors if c["dataset"] == d]
        rss = [float(r["peak_rss_mb"]) for r in by_ds.get(d, []) if r["full_data"] and r["peak_rss_mb"]
               and not r["source"].upper().startswith(("REMOTE_V2", "LOCAL_V2"))]
        counts = defaultdict(int)
        for u in ur:
            counts[u["class"]] += 1
        reg.append({"dataset": d, "rows": rows, "full_features": nfeat, "n_classes": m.get("n_classes"),
                    "arm_units_per_task": len(ur), "design_cap_units": counts["DESIGN_CAP"],
                    "measured_units": counts["MEASURED"], "estimated_units": counts["ESTIMATED"],
                    "right_censored_units": counts["RIGHT_CENSORED"], "unknown_units": counts["UNKNOWN"],
                    "evidence_class": dataset_class(ur), "task_low_s": round(low, 1),
                    "task_point_s": round(pt, 1) if pt is not None else "", "task_ceiling_s": round(high, 1),
                    "pilot_tasks": tasks, "pilot_low_core_h": round(low * tasks / 3600, 2),
                    "pilot_point_core_h": round(pt * tasks / 3600, 2) if pt is not None else "",
                    "pilot_ceiling_core_h": round(high * tasks / 3600, 2),
                    "max_full_tier": tier(rows, nfeat, sched)[0],
                    "measured_peak_rss_mb": round(max(rss), 1) if rss else "",
                    "sources": "|".join(sorted({r["source"] for r in by_ds.get(d, []) if r["full_data"]})),
                    "v2_arm_observations": len(v2),
                    "v2_mean_task_s_context": round(sum(r["seconds"] for r in v2) /
                                                    max(1, len({(r["seed"], r["protocol"]) for r in v2})), 1) if v2 else "",
                    "subsample_observations": len(subs),
                    "subsample_max_rows": max((int(c["rows"]) for c in cen), default="") if cen else "",
                    "benchmark_censors": "|".join(f"{c['budget']}@{c['rows']}:{c['outcome']}>={c['lower_bound_seconds']}s"
                                                  for c in cen)})
        for j in task_jobs(d, rows, nfeat, ur, stage, sched):
            for t in range(tasks):
                for kind in ("low", "point", "high"):
                    jobs[kind].append({**j, "seconds": j[kind], "jid": f"{j['jid']}#{t}"})
    return reg, unit_out, jobs


def scenarios(jobs, contract, worker_list=(4, 8, 16), orders=("light_first", "cost_desc")):
    sched = contract["scheduler"]
    caps = dict(sched.get("max_concurrent", {}))
    job_to = float(contract["limits"]["job_timeout_seconds"])
    out = []
    labels = {"low": "LOWER_BOUND (unknown units 0 s; censored units at the cap they reached)",
              "point": "POINT_WHERE_KNOWN (unknown / censored units at the remote arm timeout)",
              "high": "CEILING (every unit at the remote arm timeout or its measured maximum)"}
    for w in worker_list:
        for order in orders:
            for kind, label in labels.items():
                js = jobs[kind]
                mk = simulate(js, w, float(sched["memory_budget_gib"]), caps, order, sched)
                total = sum(j["seconds"] for j in js)
                longest = max((j["seconds"] for j in js), default=0.0)
                out.append({"workers": w, "order": order, "scenario": label, "jobs": len(js),
                            "jobs_by_tier": "|".join(f"{k}:{v}" for k, v in sorted(Counter(j["tier"] for j in js).items())),
                            "total_core_hours": round(total / 3600, 1), "makespan_hours": round(mk / 3600, 1),
                            "longest_job_hours": round(longest / 3600, 2),
                            "jobs_over_contract_job_timeout": sum(1 for j in js if j["seconds"] > job_to),
                            "core_hours_by_tier": "|".join(f"{t}:{sum(j['seconds'] for j in js if j['tier'] == t) / 3600:.1f}"
                                                          for t in sorted({j["tier"] for j in js})),
                            "lower_bound_hours_max(total_over_workers,longest)": round(max(total / w, longest) / 3600, 1)})
    return out


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _full_features(manifest, caches):
    for m in manifest:
        for c in caches:
            p = Path(c) / "prepared" / (m["dataset"].replace(":", "__", 1) + ".json")
            if p.exists():
                m["full_features"] = json.loads(p.read_text())["full_features"]
                m["full_features_source"] = "PREPARED_CACHE"
                break
        else:
            m["full_features"] = int(m["original_features"])
            m["full_features_source"] = "MANIFEST_ORIGINAL_FEATURES"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dest")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--contract", required=True)
    ap.add_argument("--run", action="append", default=[])
    ap.add_argument("--bench-manifest", default="")
    ap.add_argument("--bench-results", default="")
    ap.add_argument("--bench-run", action="append", default=[])
    ap.add_argument("--prepared-cache", action="append", default=[])
    a = ap.parse_args(argv)
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    manifest = list(csv.DictReader(open(a.manifest, encoding="utf-8")))
    _full_features(manifest, a.prepared_cache)
    contract = json.loads(Path(a.contract).read_text())
    frozen_rows = {m["dataset"]: int(float(m["used_rows_frozen"])) for m in manifest}
    recs = []
    for spec in a.run:
        label, d = spec.split("=", 1)
        recs += read_run(label, Path(d))
    censors = []
    if a.bench_manifest:
        bmap = bench_map(Path(a.bench_manifest), frozen_rows)
        for spec in a.bench_run:
            label, d = spec.split("=", 1)
            recs += read_run(label, Path(d), bmap)
        if a.bench_results:
            censors = bench_censors(Path(a.bench_results), bmap)
    reg, units, jobs = build(manifest, contract, recs, censors, frozen_rows)
    for r, m in zip(reg, manifest):
        r["full_features_source"] = m["full_features_source"]
    _write(dest / "COMPUTATIONAL_BUDGET_REGISTRY.csv", reg)
    _write(dest / "COST_BY_ARM_UNIT.csv", units)
    sc = scenarios(jobs, contract)
    _write(dest / "SCHEDULING_SCENARIOS.csv", sc)
    obs = [{k: r[k] for k in ("source", "dataset", "seed", "protocol", "ordering", "budget", "arm", "seconds", "status",
                              "peak_rss_mb", "full_data")} for r in recs]
    if obs:
        _write(dest / "ARM_OBSERVATIONS.csv", obs)
    print(json.dumps({"datasets": len(reg), "observations": len(recs),
                      "by_class": {c: sum(1 for r in reg if r["evidence_class"] == c)
                                   for c in sorted({r["evidence_class"] for r in reg})}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
