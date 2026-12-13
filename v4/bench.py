"""V4 EXPERIMENT driver (local engineering only; never research results).

  python -m v4.bench OUT --plan PLAN.json [--lanes N]
plan items:
  {"id", "kind": "runner", "dataset", "cache", "mode"}      a small dataset, one task (phase3.runner, local guard)
  {"id", "kind": "sample", "sample", "samples", "k", "controls", "arm_timeout", "wall_cap", "rss_cap_mb", "mode"}
       one V3 budget on an engineering benchmark sample (phase3.bench_scale child, capped)
mode: shadow (frozen rules returned, bitset compared) | replace (bitset rules returned) | plain (no patch).
Every item runs in its own capped child process; LEM2 call records go to OUT/calls/<id>.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

from phase3.bench_scale import E2E_CHILD, measure

REPO = Path(__file__).resolve().parents[1]
PREFIX = r'''
import json as _j, sys as _s
_spec = _j.loads(_s.argv[1])
if _spec.get("mode") in ("shadow", "replace"):
    from v4 import shadow as _sh
    _sh.install(_spec["calls"], _spec["mode"])
'''
RUNNER_CHILD = PREFIX + r'''
from phase3 import runner as _r
raise SystemExit(_r.main(_spec["argv"]))
'''


def run_item(out: Path, it: dict) -> dict:
    run_dir = out / "runs" / it["id"]
    calls = out / "calls" / f"{it['id']}.jsonl"
    calls.parent.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    if it["kind"] == "runner":
        spec = {"mode": it["mode"], "calls": str(calls),
                "argv": ["--out", str(run_dir), "--datasets", it["dataset"], "--seeds", "1", "--protocols", "60_20_20",
                         "--cache", it["cache"], "--evidence", "none"]}
        cmd = [sys.executable, "-c", RUNNER_CHILD, json.dumps(spec)]
    else:
        spec = {"sample": str(Path(it["samples"]) / (it["sample"].replace(":", "__") + ".pkl")), "k": it["k"],
                "protocol": "60_20_20", "out": str(run_dir), "version": "v3_single", "timeout": it["arm_timeout"],
                "controls": it["controls"], "mode": it["mode"], "calls": str(calls)}
        cmd = [sys.executable, "-c", PREFIX + E2E_CHILD, json.dumps(spec)]
    oc, m = measure(cmd, REPO, it.get("wall_cap", 3600), it.get("rss_cap_mb", 5500), out / "logs" / f"{it['id']}.log")
    return {**it, "outcome": oc, **m}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--lanes", type=int, default=1)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(a.plan).read_text())
    res_path = out / "V4_BENCH_RESULTS.jsonl"
    done = {json.loads(x)["id"] for x in res_path.read_text().splitlines()} if res_path.exists() else set()
    todo = [it for it in plan if it["id"] not in done]
    lock = threading.Lock()

    def lane(items):
        for it in items:
            r = run_item(out, it)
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
