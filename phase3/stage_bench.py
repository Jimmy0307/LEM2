"""V3.1 stage-profiling driver on the engineering benchmark samples (local; NOT research results).

Runs one V3 budget per plan item in a capped child process (phase3.bench_scale.measure: wall cap, RSS cap, host
memory guard), optionally under the stage profiler, and keeps the checkpoint so profiled and plain runs can be
compared field by field.
usage: python -m phase3.stage_bench OUT --samples DIR --plan PLAN.json [--lanes N]
plan: [{"id", "sample", "k", "controls": [...], "arm_timeout", "wall_cap", "rss_cap_mb", "profile": bool}, ...]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

from .bench_scale import E2E_CHILD, measure

REPO = Path(__file__).resolve().parents[1]
PREFIX = r'''
import json as _j, sys as _s
_spec = _j.loads(_s.argv[1])
if _spec.get("profile_dir"):
    from phase3 import stage_profile as _sp
    _sp.install(_spec["profile_dir"])
'''


def run_item(out: Path, samples: Path, it: dict) -> dict:
    run_dir = out / "runs" / it["id"]
    spec = {"sample": str(samples / (it["sample"].replace(":", "__") + ".pkl")), "k": it["k"], "protocol": "60_20_20",
            "out": str(run_dir), "version": "v3_single", "timeout": it["arm_timeout"], "controls": it["controls"],
            "profile_dir": str(out / "profile" / it["id"]) if it.get("profile") else ""}
    (out / "logs").mkdir(parents=True, exist_ok=True)
    oc, m = measure([sys.executable, "-c", PREFIX + E2E_CHILD, json.dumps(spec)], REPO, it["wall_cap"],
                    it.get("rss_cap_mb", 6000), out / "logs" / f"{it['id']}.log")
    return {**it, "outcome": oc, **m}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--samples", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--lanes", type=int, default=1)
    a = ap.parse_args(argv)
    out, samples = Path(a.out), Path(a.samples)
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(a.plan).read_text())
    res_path = out / "STAGE_BENCH_RESULTS.jsonl"
    done = {json.loads(x)["id"] for x in res_path.read_text().splitlines()} if res_path.exists() else set()
    todo = [it for it in plan if it["id"] not in done]
    lock = threading.Lock()

    def lane(items):
        for it in items:
            r = run_item(out, samples, it)
            with lock, open(res_path, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(json.dumps({k: r.get(k) for k in ("id", "outcome", "wall_seconds", "peak_rss_mb")}), flush=True)

    threads = [threading.Thread(target=lane, args=(todo[i::a.lanes],)) for i in range(a.lanes)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
