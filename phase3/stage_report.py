"""Aggregate V3.1 stage-profile records (phase3.stage_profile JSON lines) into per-arm stage tables.

usage: python -m phase3.stage_report PROFILE_DIR [PROFILE_DIR ...] --out DEST
writes DEST/STAGE_PROFILE_BY_ARM.csv   one row per (file, budget, arm, stage): calls, self / inclusive wall, CPU, peak RSS,
                                        non-OK end statuses (e.g. _Timeout); self wall of every stage in an arm sums to
                                        the arm's wall time (arm_total self = time outside the named stages)
       DEST/STAGE_SUMMARY.csv          per stage: share of all arm wall time, calls, max peak RSS
       DEST/OPEN_STAGES.csv            stages still open at the end of a file (process killed): elapsed lower bound
                                        from the last heartbeat
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


def load(paths):
    for d in paths:
        d = Path(d)
        for f in sorted(d.glob("*.jsonl") if d.is_dir() else [d]):
            recs = []
            for line in f.read_text().splitlines():
                try:
                    recs.append(json.loads(line))
                except ValueError:            # a line cut by a kill is skipped, never guessed
                    continue
            yield f, recs


def aggregate(paths):
    rows = defaultdict(lambda: {"calls": 0, "self_wall_s": 0.0, "wall_s": 0.0, "cpu_s": 0.0, "self_cpu_s": 0.0, "peak_rss_mb": 0.0,
                                "statuses": set()})
    open_rows = []
    for f, recs in load(paths):
        stack, last_hb = [], None
        for r in recs:
            if r["ev"] == "S":
                stack.append(r)
            elif r["ev"] == "E":
                if stack and stack[-1]["stage"] == r["stage"]:
                    stack.pop()
                key = (f.name, r["budget"], r["arm"], r["stage"])
                a = rows[key]
                a["calls"] += 1
                a["self_wall_s"] += r["self_wall"]
                a["wall_s"] += r["wall"]
                a["cpu_s"] += r["cpu"]
                a["self_cpu_s"] += r.get("self_cpu", 0.0)
                a["peak_rss_mb"] = max(a["peak_rss_mb"], r["peak_rss_mb"])
                if r["status"] != "OK":
                    a["statuses"].add(r["status"])
            elif r["ev"] == "H":
                last_hb = r
        for s in stack:
            el = next((x["elapsed"] for x in (last_hb or {}).get("stack", [])
                       if x["stage"] == s["stage"] and x["arm"] == s["arm"] and x["budget"] == s["budget"]), None)
            open_rows.append({"file": f.name, "budget": s["budget"], "arm": s["arm"], "stage": s["stage"],
                              "depth": s["depth"], "elapsed_lower_bound_s": el,
                              "last_heartbeat_rss_mb": (last_hb or {}).get("rss_mb")})
    return rows, open_rows


def summarize(rows):
    arm_total = sum(a["wall_s"] for (f, b, arm, st), a in rows.items() if st == "arm_total")
    per = defaultdict(lambda: {"calls": 0, "self_wall_s": 0.0, "peak_rss_mb": 0.0})
    for (f, b, arm, st), a in rows.items():
        if arm:
            name = "arm_other" if st == "arm_total" else st
        else:                                  # outside any arm: task / budget level (loading, layout, budget file)
            name = "budget:" + ("other" if st == "budget_total" else st)
        p = per[name]
        p["calls"] += a["calls"]
        p["self_wall_s"] += a["self_wall_s"]
        p["peak_rss_mb"] = max(p["peak_rss_mb"], a["peak_rss_mb"])
    out = [{"stage": st, "calls": p["calls"], "self_wall_s": round(p["self_wall_s"], 3),
            "share_of_arm_wall_pct": (round(100 * p["self_wall_s"] / arm_total, 2)
                                      if arm_total and not st.startswith("budget:") else None),
            "max_peak_rss_mb": round(p["peak_rss_mb"], 1)} for st, p in per.items()]
    return sorted(out, key=lambda r: -r["self_wall_s"]), arm_total


def _write(path, rows):
    if not rows:
        path.write_text("")
        return
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=True)
    rows, open_rows = aggregate(a.dirs)
    by_arm = [{"file": f, "budget": b, "arm": arm or "(budget)", "stage": st, "calls": v["calls"],
               "self_wall_s": round(v["self_wall_s"], 4), "wall_s": round(v["wall_s"], 4), "cpu_s": round(v["cpu_s"], 4), "self_cpu_s": round(v["self_cpu_s"], 4),
               "peak_rss_mb": round(v["peak_rss_mb"], 1), "non_ok_statuses": "|".join(sorted(v["statuses"]))}
              for (f, b, arm, st), v in sorted(rows.items())]
    summary, total = summarize(rows)
    _write(dest / "STAGE_PROFILE_BY_ARM.csv", by_arm)
    _write(dest / "STAGE_SUMMARY.csv", summary)
    _write(dest / "OPEN_STAGES.csv", open_rows)
    print(json.dumps({"arm_wall_s": round(total, 3), "stages": len(summary), "open_stages": len(open_rows)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
