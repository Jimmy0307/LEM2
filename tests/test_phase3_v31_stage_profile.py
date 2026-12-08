"""V3.1 stage-level observability (P3): profiled runs are identical to plain runs, every requested stage is
recorded, self times add up to the arm time, and timed-out / killed stages still leave timing records."""
from __future__ import annotations

import csv
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from phase3 import stage_report  # noqa: E402
from phase3.compare_v2_v3 import compare  # noqa: E402
from phase3.orderings import budgets_for  # noqa: E402

CACHE = Path(os.environ.get("LEM2_V3_TEST_CACHE", "/home/user/lem2_backend_runs/v3_dev/cache"))
DS = "OML51:openml_1480"
pytestmark = pytest.mark.skipif(not (CACHE / "prepared" / "OML51__openml_1480.json").exists(),
                                reason="prepared cache for openml_1480 not available")
REQUESTED = {"data_loading", "layout", "discretization", "local_exact_reduct", "global_exact_reduct", "greedy_reduct",
             "lem2_induction", "rule_context", "rule_matching", "conflict_resolution", "rule_table",
             "checkpoint_persistence"}


def _args(out, orderings="SOURCE", budgets=""):
    a = ["--out", str(out), "--datasets", DS, "--seeds", "1", "--protocols", "60_20_20", "--orderings", orderings,
         "--cache", str(CACHE), "--evidence", "all"]
    return a + (["--budgets", budgets] if budgets else [])


def _env(prof=None, **kw):
    e = {**os.environ, "PYTHONHASHSEED": "0", "LEM2_PHASE3_REMOTE": "0", **kw}
    if prof:
        e["LEM2_STAGE_PROFILE_DIR"] = str(prof)
    return e


def test_profiled_runner_is_identical_and_covers_every_stage(tmp_path):
    plain, prof_run, prof = tmp_path / "plain", tmp_path / "prof_run", tmp_path / "profile"
    for mod, out, env in (("phase3.runner", plain, _env()), ("phase3.stage_profile", prof_run, _env(prof))):
        p = subprocess.run([sys.executable, "-m", mod, *_args(out)], cwd=ROOT, capture_output=True, text=True,
                           timeout=900, env=env)
        assert p.returncode == 0, p.stdout + p.stderr
    counts, table, succ, mism = compare(str(plain), str(prof_run))
    assert counts["common"] > 0 and not counts["only_v2"] and not counts["only_v3"] and not succ and not mism
    assert not list(prof_run.glob("**/*stage*")), "profile records must never enter the run directory"
    rows, open_rows = stage_report.aggregate([prof])
    assert not open_rows
    assert REQUESTED <= {k[3] for k in rows}
    by_arm = {}
    for (f, b, arm, st), v in rows.items():
        if arm:
            by_arm.setdefault((f, b, arm), {})[st] = v
    assert by_arm
    for key, st in by_arm.items():
        total = st["arm_total"]["wall_s"]
        inside = sum(v["self_wall_s"] for s, v in st.items() if s not in ("checkpoint_persistence",))
        assert abs(inside - total) <= 0.01 * total + 0.002, (key, inside, total)
    dest = tmp_path / "report"
    assert stage_report.main([str(prof), "--out", str(dest)]) == 0
    summary = list(csv.DictReader(open(dest / "STAGE_SUMMARY.csv")))
    shares = sum(float(r["share_of_arm_wall_pct"]) for r in summary if r["share_of_arm_wall_pct"]
                 and r["stage"] != "checkpoint_persistence")
    assert 99.0 <= shares <= 101.0


SLOW_CHILD = r'''
import json, sys, time
spec = json.loads(sys.argv[1])
import phase3.controls as K, phase3.fast.induce as FI, phase3.runner as R
def slow(f):
    def g(*a, **k):
        time.sleep(spec["sleep"])
        return f(*a, **k)
    return g
K.induce_lem2_on_reduct, FI.induce_lem2_on_reduct = slow(K.induce_lem2_on_reduct), slow(FI.induce_lem2_on_reduct)
if spec["timeout"]:
    guard = R.guarded
    R.guarded = lambda fn, timeout: guard(fn, spec["timeout"])
from phase3 import stage_profile
raise SystemExit(stage_profile.main(spec["argv"]))
'''


def _budget():
    full = json.loads((CACHE / "prepared" / "OML51__openml_1480.json").read_text())["full_features"]
    return next(lab for lab, _k, st in budgets_for(full) if st == "APPLICABLE")


def test_timed_out_stage_is_recorded_with_its_time(tmp_path):
    prof = tmp_path / "profile"
    spec = {"sleep": 3, "timeout": 1, "argv": _args(tmp_path / "run", "RANDOM", _budget())}
    p = subprocess.run([sys.executable, "-c", SLOW_CHILD, json.dumps(spec)], cwd=ROOT, capture_output=True, text=True,
                       timeout=600, env=_env(prof))
    assert p.returncode == 0, p.stdout + p.stderr
    rows, _ = stage_report.aggregate([prof])
    lem = [v for k, v in rows.items() if k[3] == "lem2_induction"]
    assert lem and all("_Timeout" in v["statuses"] for v in lem)
    assert all(0.9 <= v["wall_s"] / v["calls"] < 3.0 for v in lem)       # stopped by the 1 s guard, time kept


def test_killed_stage_leaves_a_lower_bound(tmp_path):
    prof = tmp_path / "profile"
    spec = {"sleep": 60, "timeout": 0, "argv": _args(tmp_path / "run", "RANDOM", _budget())}
    proc = subprocess.Popen([sys.executable, "-c", SLOW_CHILD, json.dumps(spec)], cwd=ROOT, env=_env(
        prof, LEM2_STAGE_PROFILE_HEARTBEAT_S="0.2"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline, seen = time.time() + 300, False
    while time.time() < deadline and not seen:
        for f in prof.glob("*.jsonl") if prof.exists() else []:
            seen = any('"ev": "H"' in x and "lem2_induction" in x for x in f.read_text().splitlines())
        time.sleep(0.1)
    assert seen, "no heartbeat inside lem2_induction"
    time.sleep(0.5)
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=60)
    _, open_rows = stage_report.aggregate([prof])
    lem = [r for r in open_rows if r["stage"] == "lem2_induction"]
    assert lem and lem[0]["elapsed_lower_bound_s"] and lem[0]["elapsed_lower_bound_s"] >= 0.2
    assert {r["stage"] for r in open_rows} >= {"lem2_induction", "arm_total", "budget_total"}
