"""V3.1 computational-budget registry (P4): evidence classes are never mixed, nothing is extrapolated across
datasets or from subsamples, and the scheduling replay matches the contract's job grouping and admission rules."""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from phase3 import config as C  # noqa: E402
from phase3 import cost_registry as R  # noqa: E402
from phase3.orderings import budgets_for  # noqa: E402
from phase3.scheduler import build_jobs  # noqa: E402

CONTRACT = json.loads((ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json").read_text())
CACHE = Path(os.environ.get("LEM2_V3_TEST_CACHE", "/home/user/lem2_backend_runs/v3_dev/cache"))


def _rec(arm, sec, status="OK", ordering="SOURCE", budget="F2", full=True, source="LOCAL_V3_PROBE"):
    return {"source": source, "dataset": "D", "seed": "seed01", "protocol": "60_20_20", "ordering": ordering,
            "budget": budget, "arm": arm, "seconds": sec, "status": status, "censored": "TIMEOUT>" in status,
            "design_cap": False, "peak_rss_mb": None, "full_data": full}


def test_classify_keeps_evidence_classes_apart():
    units = [("SOURCE", "F2", 2, "C0", False), ("MI_TRAIN", "F2", 2, "C0", False), ("SOURCE", "F2", 2, "C1", False),
             ("SOURCE", "F2", 2, "F1", False), ("SOURCE", "F16", 16, "C0", True)]
    recs = [_rec("C0", 4.0), _rec("C1", 600.0, "RESOURCE_BLOCKED: TIMEOUT>600s"),
            _rec("F1", 9.0, full=False),                                     # subsample: context only
            _rec("F1", 1.0, source="REMOTE_V2_PILOT")]                       # V2: context only
    got = {(u["ordering"], u["arm"]): u for u in R.classify(units, recs, 3600.0) if u["budget"] == "F2"}
    assert got[("SOURCE", "C0")]["class"] == "MEASURED" and got[("SOURCE", "C0")]["point"] == 4.0
    assert got[("MI_TRAIN", "C0")]["class"] == "ESTIMATED"                   # same dataset, budget and arm
    c1 = got[("SOURCE", "C1")]
    assert c1["class"] == "RIGHT_CENSORED" and c1["low"] == 600.0 and c1["point"] is None and c1["high"] == 3600.0
    f1 = got[("SOURCE", "F1")]
    assert f1["class"] == "UNKNOWN" and f1["low"] == 0.0 and f1["high"] == 3600.0
    assert got[("SOURCE", "C0")]["high"] <= 3600.0
    assert R.classify([("SOURCE", "F16", 16, "C0", True)], [], 3600.0)[0]["class"] == "DESIGN_CAP"


def test_units_follow_frozen_controls_and_design_cap():
    units = R.units_for(20, ["SOURCE", "RANDOM"])
    n_budgets = sum(1 for _l, _k, st in budgets_for(20) if st == "APPLICABLE")
    assert len(units) == n_budgets * (len(C.CONTROLS_BY_ORDERING["SOURCE"]) + len(C.CONTROLS_BY_ORDERING["RANDOM"]))
    assert all(cap == (arm in R.EXACT and k > C.MAX_EXACT_FEATURES) for _o, _b, k, arm, cap in units)


def test_simulation_respects_tier_caps_and_memory():
    sched = {"memory_tiers": [{"name": "S", "max_cells": 10, "reservation_gib": 1},
                              {"name": "L", "max_cells": None, "reservation_gib": 8}]}
    jobs = [{"jid": f"L{i}", "tier": "L", "res": 8.0, "cells": 100, "seconds": 10.0} for i in range(3)]
    assert R.simulate(jobs, 16, 56, {"L": 2}, "light_first", sched) == 20.0       # cap 2 concurrent L
    assert R.simulate(jobs, 16, 16, {}, "light_first", sched) == 20.0             # memory 16 GiB = 2 x 8
    assert R.simulate(jobs, 16, 56, {}, "light_first", sched) == 10.0
    with pytest.raises(ValueError):
        R.simulate(jobs, 16, 4, {}, "light_first", sched)


@pytest.mark.skipif(not (CACHE / "prepared" / "OML51__openml_1480.json").exists(), reason="cache not available")
def test_task_jobs_match_the_scheduler_grouping(tmp_path):
    ds = "OML51:openml_1480"
    man = tmp_path / "m.csv"
    with open(man, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["dataset"])
        w.writerow([ds])
    stage = {**CONTRACT["stages"]["pilot"], "seeds": [1], "protocols": ["60_20_20"]}
    jobs, _ = build_jobs(str(man), stage, CONTRACT["scheduler"], str(CACHE))
    nfeat = json.loads((CACHE / "prepared" / "OML51__openml_1480.json").read_text())["full_features"]
    rows = jobs[0].rows
    mine = R.task_jobs(ds, rows, nfeat, R.classify(R.units_for(nfeat, stage["orderings"]), [], 3600.0), stage,
                       CONTRACT["scheduler"])
    assert sorted((j["tier"], j["res"], j["cells"]) for j in mine) == \
        sorted((j.tier, j.reservation_gib, j.cost) for j in jobs)
