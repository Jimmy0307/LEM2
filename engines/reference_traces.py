"""Build / verify sealed E0 reference traces (reference code only; one lane per environment).

  lem2_venv         : --lane lem2 | drsa_domlem
  lem2_layer2/.venv : --lane prism | ripper_style
Each trace's golden payload must reproduce the stored golden payload_sha256 before it is written; traces are never
overwritten.  Backends replay PRISM / RIPPER-style rules from these traces (their induction is not ported).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from reference_baseline import golden

from . import trace as T

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "reference_baseline" / "golden"
TRACES = Path(__file__).resolve().parent / "reference_trace"
CACHE = str(ROOT / "reference_baseline" / "fixture_data")
LANES = ("lem2", "prism", "ripper_style", "drsa_domlem")


def reference_traces(lane: str):
    if lane == "drsa_domlem":
        for name in golden.DRSA_FIXTURES:
            t, p = T.drsa_run(name)
            yield f"{lane}/{name}.json", t, p
        return
    from harness.components import DatasetRegistry
    from harness.contracts import SCENARIOS
    reg = DatasetRegistry(csv_cache=CACHE)
    for ds in golden.FIXTURE_DATASETS:
        data = reg.load(ds)
        golden.resource_gate(data.frame, ds)
        for sc in SCENARIOS:
            t, p = T.equality_run(data, lane, sc)
            yield f"{lane}/{ds.replace(':', '__', 1)}__seed01__{sc}.json", t, p


def load(rel: str) -> dict:
    return json.loads((TRACES / rel).read_text(encoding="utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--lane", required=True, choices=LANES)
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    env = golden.environment()
    ok, n = True, 0
    for rel, t, p in reference_traces(a.lane):
        n += 1
        gsha = json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]
        if T.sha(p) != gsha:
            print(f"{rel}: E0 payload does not reproduce golden -> refusing", file=sys.stderr)
            ok = False
            continue
        tsha = T.sha(t)
        path = TRACES / rel
        if a.verify:
            same = path.exists() and load(rel)["trace_sha256"] == tsha
            ok &= same
            print(rel, "trace_match", same)
            continue
        if path.exists():
            raise SystemExit(f"{path} exists; reference traces are never overwritten")
        path.parent.mkdir(parents=True, exist_ok=True)
        sealed = golden.seal(t)
        path.write_text(json.dumps({"trace": sealed["payload"], "trace_sha256": sealed["payload_sha256"],
                                    "golden_payload_sha256": gsha, "trace_version": T.TRACE_VERSION,
                                    "environment": env}, sort_keys=True, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(rel, "written", tsha[:12])
    print(json.dumps({"lane": a.lane, "fixtures": n, "all_ok": ok}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
