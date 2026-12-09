"""V3.1 non-destructive / resumable checkpoint audit (P1) and bounded-parallel audit execution (P2).

Real runner + scheduler on the small cached openml_1480 only. The audited "V2" run is a V3 runner output with the V3
execution fields removed (exactly what makes a V2 checkpoint COMPATIBLE_V2 for the audit); its science is identical.
"""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from phase3 import audit_state as S  # noqa: E402
from phase3 import checkpoint_audit as A  # noqa: E402
from phase3 import config as C  # noqa: E402
from phase3.compare_v2_v3 import compare  # noqa: E402

CACHE = Path(os.environ.get("LEM2_V3_TEST_CACHE", "/home/user/lem2_backend_runs/v3_dev/cache"))
DS = "OML51:openml_1480"
CONTRACT = ROOT / "phase3/remote/REMOTE_EXPERIMENT_CONTRACT_V3.json"
needs_cache = pytest.mark.skipif(not (CACHE / "prepared" / "OML51__openml_1480.json").exists(),
                                 reason="prepared cache for openml_1480 not available")
N = 8
ENV = {**os.environ, "PYTHONHASHSEED": "0", "LEM2_PHASE3_REMOTE": "0"}


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, timeout=60)


@pytest.mark.skipif(_git("rev-parse", "HEAD").returncode != 0, reason="no git repository")
def test_known_producers_and_this_tree_share_the_v3_compute_fingerprint():
    assert S.compute_fingerprint(ROOT) == S.V31_COMPUTE_FINGERPRINT, "compute sources changed without a declaration"
    assert S.fingerprint_compatible(S.V3_COMPUTE_FINGERPRINT, S.V31_COMPUTE_FINGERPRINT)   # DEFECT-V31-01 only
    assert not S.fingerprint_compatible("f" * 64, S.V31_COMPUTE_FINGERPRINT)
    for commit, fp in S.KNOWN_PRODUCER_FINGERPRINTS.items():
        if _git("cat-file", "-e", commit).returncode != 0:
            continue
        allf = _git("ls-tree", "-r", "--name-only", commit).stdout.decode().split()
        names = set()
        for g in S.COMPUTE_GLOBS:
            if "**" in g:
                names |= {f for f in allf if f.startswith(g.split("/**")[0] + "/") and f.endswith(".py")}
            else:
                names |= {f for f in allf if fnmatch.fnmatch(f, g) and f.count("/") == g.count("/")}
        got = S.compute_fingerprint(ROOT, lambda n: _git("show", f"{commit}:{n}").stdout, sorted(names))
        assert got == fp, commit


# -------------------------------------------------------------------------------------------------- fixtures --
@pytest.fixture(scope="module")
def v2run(tmp_path_factory):
    """A COMPATIBLE_V2 run of one task (seed 1, 60_20_20, four orderings, evidence none)."""
    direct = tmp_path_factory.mktemp("direct")
    p = subprocess.run([sys.executable, "-m", "phase3.runner", "--out", str(direct), "--datasets", DS, "--seeds", "1",
                        "--protocols", "60_20_20", "--cache", str(CACHE), "--evidence", "none"],
                       cwd=ROOT, capture_output=True, text=True, timeout=900, env=ENV)
    assert p.returncode == 0, p.stdout + p.stderr
    v2 = tmp_path_factory.mktemp("v2")
    for f in direct.glob("checkpoints/*/*.json"):
        rec = json.loads(f.read_text())
        for k in ("execution_version", "scientific_params_sha256", "amendment", "contract_sha256", "execution"):
            rec.pop(k, None)
        dst = v2 / f.relative_to(direct)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(rec))
    man = json.loads((direct / "RUN_MANIFEST.json").read_text())
    (v2 / "RUN_MANIFEST.json").write_text(json.dumps({k: man[k] for k in ("params_sha256", "prereg_version",
                                                                           "evidence_mode", "execution")}))
    return v2


def _audit(v2, out, *extra, check=None):
    p = subprocess.run([sys.executable, "-m", "phase3.checkpoint_audit", str(v2), str(out), "--cache", str(CACHE),
                        "--sample", str(N), *extra], cwd=ROOT, capture_output=True, text=True, timeout=1800, env=ENV)
    if check is not None:
        assert p.returncode == check, p.stdout + p.stderr
    return p


def _report(out):
    return json.loads((out / "CHECKPOINT_AUDIT.json").read_text())


def _arm_state(out):
    arms = out / "sample_v3" / "checkpoints" / DS.replace(":", "__", 1) / "arms"
    files = {p.name: S.sha_file(p) for p in arms.glob("*.json") if not p.name.endswith(".attempts.json")}
    att = {p.name: json.loads(p.read_text()) for p in arms.glob("*.attempts.json")}
    return files, att


def _evidence_view(out):
    out_ = {}
    for p in (out / "budget_evidence").glob("*.json"):
        r = json.loads(p.read_text())
        out_[r["budget_id"]] = {k: r[k] for k in ("v2_sha256", "fields_compared", "field_differences", "compare",
                                                  "success_set_changes", "mismatches", "v3_arm_status")}
    return out_


def _same_science(a, b):
    counts, table, succ, mism = compare(str(a / "sample_v3"), str(b / "sample_v3"))
    assert counts["only_v2"] == 0 and counts["only_v3"] == 0 and counts["common"] == N
    assert not succ and not mism, (succ, mism[:5])


# ---------------------------------------------------------------------------------------- P2 parity & resume --
@needs_cache
def test_sequential_parallel_and_interrupted_audits_are_identical(tmp_path, v2run):
    seq, par, cut = tmp_path / "seq", tmp_path / "par", tmp_path / "cut"
    _audit(v2run, seq, "--resume-test", check=0)
    _audit(v2run, par, "--resume-test", "--workers", "3", "--order", "cost_desc", "--memory-budget-gib", "6", check=0)
    first = _audit(v2run, cut, "--stop-after-jobs", "3", check=A.EXIT_INCOMPLETE)
    rep = _report(cut)
    assert rep["status"] == "INCOMPLETE" and rep["statistics"]["completion"]["budgets_complete"] == 3, first.stdout
    assert len(list((cut / "budget_evidence").glob("*.json"))) == 3          # evidence persisted per budget
    files0, att0 = _arm_state(cut)
    _audit(v2run, cut, "--resume-test", check=0)
    files1, att1 = _arm_state(cut)
    for name, sha in files0.items():                                         # finished arms never recomputed
        assert files1[name] == sha
        assert att1[name.replace(".json", ".attempts.json")] == att0[name.replace(".json", ".attempts.json")]
    for out in (par, cut):
        _same_science(seq, out)
        assert _evidence_view(out) == _evidence_view(seq)
        r = _report(out)
        assert r["status"] == "COMPATIBLE" and r["integrity"]["pass"] and r["resume"]["pass"]
        assert r["statistics"]["parity"] == _report(seq)["statistics"]["parity"]
    assert _report(par)["recompute"]["execution_policy"]["workers"] == 3
    led = S.ledger_records(cut)
    assert [r["event"] for r in led] == ["START", "COMPUTE_BEGIN", "END", "START", "COMPUTE_BEGIN", "END"]
    assert json.loads((cut / S.MANIFEST).read_text())["frozen_by_attempt"] == led[0]["attempt_id"]


def _wait_open_attempt(out, proc, need_done=1, timeout=600):
    arms = out / "sample_v3" / "checkpoints" / DS.replace(":", "__", 1) / "arms"
    deadline = time.time() + timeout
    while time.time() < deadline and proc.poll() is None:
        if arms.exists():
            done = [p for p in arms.glob("*.json") if not p.name.endswith(".attempts.json")]
            for p in arms.glob("*.attempts.json"):
                try:
                    att = json.loads(p.read_text())
                except ValueError:
                    continue
                if att and att[-1]["state"] == "STARTED" and len(done) >= need_done:
                    return p
        time.sleep(0.005)
    return None


@needs_cache
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL])
def test_batch_deadline_kill_then_resume(tmp_path, v2run, sig):
    """The 24 h deadline sends SIGTERM (timeout -s TERM), then SIGKILL; both leave a resumable, intact state."""
    out = tmp_path / "out"
    proc = subprocess.Popen([sys.executable, "-m", "phase3.checkpoint_audit", str(v2run), str(out), "--cache",
                             str(CACHE), "--sample", str(N)], cwd=ROOT, env=ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, start_new_session=True)
    hit = _wait_open_attempt(out, proc)
    assert hit, "no open arm attempt observed"
    files0, att0 = _arm_state(out)
    os.killpg(proc.pid, sig)
    if sig == signal.SIGKILL:                 # a killed container takes the job process groups with it
        pid = json.loads(hit.read_text())[-1]["pid"]
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.communicate(timeout=600)
    if sig == signal.SIGTERM:
        assert proc.returncode == 75 and _report(out)["status"] == "INCOMPLETE"
    for name, att in json.loads(json.dumps(att0)).items():
        if att and att[-1]["state"] == "STARTED":
            att0[name] = att[:-1]                                  # the interrupted attempt gets closed, not lost
    _audit(v2run, out, check=0)
    files1, att1 = _arm_state(out)
    assert all(files1[n] == h for n, h in files0.items())
    for name, att in att0.items():
        assert att1[name][:len(att)] == att
    for att in att1.values():                     # every interrupted arm attempt is kept, closed, and then completed
        assert all(a["state"] == "ENDED" for a in att) and att[-1]["failure_class"] is None
    n_int = sum(1 for att in att1.values() for a in att if a["outcome"] == "INTERRUPTED")
    rep = _report(out)
    assert rep["status"] == "COMPATIBLE" and rep["statistics"]["completion"]["interrupted_arm_attempts"] == n_int
    want = "OPERATOR_INTERRUPT" if sig == signal.SIGTERM else "KILLED_UNATTRIBUTED"
    assert rep["recompute"]["job_failure_classes"].get(want, 0) >= 1      # the killed job is on record
    events = [r["event"] for r in S.ledger_records(out)]
    assert events[-3:] == ["START", "COMPUTE_BEGIN", "END"]
    if sig == signal.SIGKILL:
        assert "ENDED_UNRECORDED" in events


# ------------------------------------------------------------------------- P1 legacy adoption + finalized timeout --
def _first_applicable(v2run):
    rows = A.inventory(v2run)[0]
    m = S.derive_sample(v2run, rows, 20261207, N)
    i = next(i for i, e in enumerate(m["budgets"]) if e["budget_status"] == "APPLICABLE")
    return m, i


LEGACY_CHILD = r'''
import json, os, signal, sys, time
spec = json.loads(sys.argv[1])
import phase3.runner as R
orig, guard = R.fit_control, R.guarded
R.guarded = lambda fn, timeout: guard(fn, 2)              # frozen parameters untouched (R2 would refuse otherwise)
def patched(control, *a, **k):
    if control == spec["timeout_arm"]:
        time.sleep(6)                                     # finalized by the frozen guard path as TIMEOUT>2s
    if control == spec["kill_arm"]:
        os.kill(os.getpid(), signal.SIGKILL)              # the batch deadline kills the process mid-arm
    return orig(control, *a, **k)
R.fit_control = patched
R.main(spec["argv"])
'''


def _make_legacy_out(tmp_path, v2run):
    """An OUT exactly as the pre-V3.1 audit leaves it after a deadline kill: progress file, scratch copies, and a
    partial budget with one finalized TIMEOUT arm and one arm attempt left open."""
    m, i = _first_applicable(v2run)
    e = m["budgets"][i]
    arms = list(C.CONTROLS_BY_ORDERING[e["ordering"]])
    t_arm = next(x for x in arms if x not in ("C1", "F3", "F4"))
    k_arm = arms[arms.index(t_arm) + 1]
    out = tmp_path / "legacy"
    (out / "sample_v2" / e["file"]).parent.mkdir(parents=True)
    for b in m["budgets"][:i + 1]:
        shutil.copy2(v2run / b["file"], out / "sample_v2" / b["file"])
    argv = ["--out", str(out / "sample_v3"), "--datasets", e["dataset"], "--seeds", str(e["seed"]), "--protocols",
            e["protocol"], "--orderings", e["ordering"], "--budgets", e["budget"], "--cache", str(CACHE), "--evidence",
            m["evidence_mode"], "--contract", str(CONTRACT)]
    p = subprocess.run([sys.executable, "-c", LEGACY_CHILD, json.dumps({"timeout_arm": t_arm, "kill_arm": k_arm,
                                                                        "argv": argv})],
                       cwd=ROOT, capture_output=True, text=True, timeout=600, env=ENV)
    assert p.returncode == -signal.SIGKILL, p.stdout + p.stderr
    (out / "RECOMPUTE_PROGRESS.json").write_text(json.dumps({"completed_samples": i, "total_samples": N, "runs": [
        {"file": b["file"], "v3_rc": 0} for b in m["budgets"][:i + 1]]}))
    return out, e, t_arm, k_arm


@needs_cache
def test_legacy_partial_audit_is_adopted_and_finalized_timeout_never_retried(tmp_path, v2run):
    out, e, t_arm, k_arm = _make_legacy_out(tmp_path, v2run)
    arms = out / "sample_v3" / "checkpoints" / e["dataset"].replace(":", "__", 1) / "arms"
    stem = S.stem_of(e)
    t_file = arms / f"{stem}__{t_arm}.json"
    t_sha = S.sha_file(t_file)
    assert json.loads(t_file.read_text())["entry"]["status"].startswith("RESOURCE_BLOCKED: TIMEOUT>")
    refused = _audit(v2run, out)                                     # R3: producer must be declared
    assert refused.returncode != 0 and "legacy-producer-commit" in refused.stdout + refused.stderr
    assert _audit(v2run, out, "--legacy-producer-commit", "0000000000").returncode != 0
    _audit(v2run, out, "--legacy-producer-commit", "528afd9e", check=0)
    assert S.sha_file(t_file) == t_sha                                # finalized TIMEOUT reused, not retried
    assert len(json.loads((arms / f"{stem}__{t_arm}.attempts.json").read_text())) == 1
    k_att = json.loads((arms / f"{stem}__{k_arm}.attempts.json").read_text())
    assert [a["failure_class"] for a in k_att] == ["INTERRUPTED_UNCLASSIFIED", None]
    rep = _report(out)
    st = rep["statistics"]
    assert st["resource_failures"]["v3_arm_timeouts"] == 1
    assert st["resource_failures"]["success_set_change_direction"] == {"V2_OK->V3_BLOCKED": 1}
    assert st["parity"]["field_differences"] == 0 and st["completion"]["budgets_complete"] == N
    assert rep["adoption"]["legacy_producer"].startswith("528afd9e") and rep["integrity"]["pass"]
    inv = json.loads((out / S.LEGACY_INVENTORY).read_text())
    assert any(k.endswith(f"{stem}__{t_arm}.json") for k in inv["files"])
    assert (out / "history").exists() and json.loads((out / "history" / rep["attempt_id"] /
                                                      "RECOMPUTE_PROGRESS.json").read_text())["runs"]


# ------------------------------------------------------------------------------------------------- refusals --
@needs_cache
def test_refusals_never_modify_state(tmp_path, v2run):
    out = tmp_path / "out"
    _audit(v2run, out, "--stop-after-jobs", "2", check=A.EXIT_INCOMPLETE)
    snap = S.tree_inventory(out, ("sample_v2", "sample_v3", "budget_evidence"))
    reports = {n: S.sha_file(out / n) for n in ("CHECKPOINT_AUDIT.json", "CHECKPOINT_INVENTORY.csv", S.MANIFEST)}

    def refused(p, word):
        assert p.returncode == S.EXIT_REFUSED and word in p.stderr, p.stdout + p.stderr
        assert {n: S.sha_file(out / n) for n in reports} == reports         # refused before any report write
        assert not (out / "history").exists() or not any((out / "history").iterdir())

    refused(_audit(v2run, out, "--seed", "7"), "R1")                                 # R1: another sample
    tampered = out / "sample_v2" / json.loads((out / S.MANIFEST).read_text())["budgets"][0]["file"]
    original = tampered.read_bytes()
    tampered.write_bytes(original + b" ")
    refused(_audit(v2run, out), "R1")
    tampered.write_bytes(original)
    foreign = out / "sample_v3" / "checkpoints" / "OML51__openml_1480" / "arms" / "seed09__80_20__SOURCE__F2__C0.json"
    foreign.write_text("{}")
    refused(_audit(v2run, out), "R4")
    foreign.unlink()
    refused(_audit(v2run, out, "--memory-budget-gib", "999"), "exceeds the contract")
    with S.AuditLock(out):                                                           # duplicate invocation
        assert _audit(v2run, out).returncode == S.EXIT_REFUSED
    assert all(r.get("status") == "REFUSED" for r in S.ledger_records(out) if r["event"] == "END"
               and r.get("refusal"))
    assert sum(1 for r in S.ledger_records(out) if r["event"] == "COMPUTE_BEGIN") == 1
    st = _audit(v2run, out, "--status-only", check=A.EXIT_INCOMPLETE)
    assert _report(out)["recompute"]["status_only"], st.stdout
    assert S.tree_inventory(out, ("sample_v2", "sample_v3", "budget_evidence")) == snap
    assert [r["status"] for r in S.ledger_records(out) if r["event"] == "END"][-1] == "INCOMPLETE"



FP_CHILD = r"""
import sys
from phase3 import audit_state as S, checkpoint_audit as A
S.compute_fingerprint = lambda repo, *a, **k: "f" * 64            # a checkout with other compute sources
raise SystemExit(A.main(sys.argv[1:]))
"""


@needs_cache
def test_refused_foreign_fingerprint_does_not_poison_the_out(tmp_path, v2run):
    """Review H1: an invocation from a different checkout is refused and leaves no producer record behind."""
    out = tmp_path / "out"
    _audit(v2run, out, "--stop-after-jobs", "1", check=A.EXIT_INCOMPLETE)
    for extra in ((), ("--status-only",)):
        p = subprocess.run([sys.executable, "-c", FP_CHILD, str(v2run), str(out), "--cache", str(CACHE), "--sample",
                            str(N), *extra], cwd=ROOT, capture_output=True, text=True, timeout=600, env=ENV)
        assert p.returncode == S.EXIT_REFUSED and "R3" in p.stderr, p.stdout + p.stderr
    assert S.producer_fingerprints(out) == {S.compute_fingerprint(ROOT)}
    _audit(v2run, out, check=0)
    fresh = tmp_path / "fresh"                                             # status-only never records a producer
    p = subprocess.run([sys.executable, "-c", FP_CHILD, str(v2run), str(fresh), "--cache", str(CACHE), "--sample",
                        str(N), "--status-only"], cwd=ROOT, capture_output=True, text=True, timeout=600, env=ENV)
    assert p.returncode == A.EXIT_INCOMPLETE, p.stdout + p.stderr
    assert S.producer_fingerprints(fresh) == set()
    _audit(v2run, fresh, check=0)


@needs_cache
def test_failed_job_blocks_until_the_operator_requeues_it(tmp_path, v2run):
    """Review H2: a FAILED budget job (program / I/O error) is reported BLOCKED (exit 6), never retried silently;
    --requeue-failed-jobs resumes it with its attempt history kept."""
    bad = tmp_path / "bad_cache"
    shutil.copytree(CACHE, bad)
    pkl = bad / "prepared" / "OML51__openml_1480.pkl"
    pkl.write_bytes(pkl.read_bytes()[:-1] + b"\x00")                      # FETCH record no longer matches
    out = tmp_path / "out"
    p = subprocess.run([sys.executable, "-m", "phase3.checkpoint_audit", str(v2run), str(out), "--cache", str(bad),
                        "--sample", str(N), "--stop-after-jobs", "1"], cwd=ROOT, capture_output=True, text=True,
                       timeout=900, env=ENV)
    assert p.returncode == A.EXIT_BLOCKED, p.stdout + p.stderr
    rep = _report(out)
    assert rep["status"] == "BLOCKED" and rep["recompute"]["failed_jobs"] == 1
    _audit(v2run, out, check=A.EXIT_BLOCKED)                               # no silent retry with the good cache
    assert _report(out)["recompute"]["failed_jobs"] == 1
    _audit(v2run, out, "--requeue-failed-jobs", check=0)
    rep = _report(out)
    assert rep["status"] == "COMPATIBLE" and rep["statistics"]["completion"]["budgets_complete"] == N
    assert len(rep["recompute"]["requeued_jobs"]) == 1
    jobs = [json.loads(f.read_text()) for f in (out / "sample_v3" / "scheduler" / "jobs").glob("*.json")]
    sources = [at.get("source") for j in jobs for at in j["attempts"]]
    assert sources.count("AUDIT_OPERATOR_REQUEUE") == 1
    assert [r for r in S.ledger_records(out) if r["event"] == "REQUEUE"]


@needs_cache
def test_checkpoints_without_run_manifest_are_refused(tmp_path, v2run):
    """Review M4: provenance of existing V3 checkpoints must be checkable (R2), and budget checkpoints carry the
    contract / execution mode of this invocation (R5)."""
    out = tmp_path / "out"
    _audit(v2run, out, "--stop-after-jobs", "2", check=A.EXIT_INCOMPLETE)
    mf = out / "sample_v3" / "RUN_MANIFEST.json"
    keep = mf.read_bytes()
    mf.unlink()
    p = _audit(v2run, out)
    assert p.returncode == S.EXIT_REFUSED and "no RUN_MANIFEST" in p.stderr
    mf.write_bytes(keep)
    b = next((out / "sample_v3" / "checkpoints").glob("*/*.json"))
    rec = json.loads(b.read_text())
    b.write_text(json.dumps({**rec, "execution": "REMOTE"}))
    p = _audit(v2run, out)
    assert p.returncode == S.EXIT_REFUSED and "R5" in p.stderr


PRE_FIX_CHILD = r"""
import sys
from phase3 import audit_state as S, checkpoint_audit as A
S.compute_fingerprint = lambda repo, *a, **k: S.V3_COMPUTE_FINGERPRINT     # the pre-fix (DEFECT-V31-01) producer
raise SystemExit(A.main(sys.argv[1:]))
"""


@needs_cache
def test_pre_fix_producer_is_adopted_under_the_declared_equivalence(tmp_path, v2run):
    """D2 option A: a partial audit computed by the pre-fix code (V3 fingerprint) resumes under the fixed code; the
    adopted arms are reused byte-identically and the result equals a fresh audit by the fixed code."""
    out, ref = tmp_path / "out", tmp_path / "ref"
    p = subprocess.run([sys.executable, "-c", PRE_FIX_CHILD, str(v2run), str(out), "--cache", str(CACHE), "--sample",
                        str(N), "--stop-after-jobs", "3"], cwd=ROOT, capture_output=True, text=True, timeout=900,
                       env=ENV)
    assert p.returncode == A.EXIT_INCOMPLETE, p.stdout + p.stderr
    assert S.producer_fingerprints(out) == {S.V3_COMPUTE_FINGERPRINT}
    files0, att0 = _arm_state(out)
    _audit(v2run, out, check=0)
    files1, att1 = _arm_state(out)
    assert all(files1[n] == h for n, h in files0.items()) and all(att1[n] == a for n, a in att0.items())
    rep = _report(out)
    assert rep["adoption"]["declared_equivalences_used"] == ["DEFECT-V31-01 loader cache path"]
    assert S.producer_fingerprints(out) == {S.V3_COMPUTE_FINGERPRINT, S.V31_COMPUTE_FINGERPRINT}
    _audit(v2run, ref, check=0)
    _same_science(ref, out)
    assert _evidence_view(out) == _evidence_view(ref)
