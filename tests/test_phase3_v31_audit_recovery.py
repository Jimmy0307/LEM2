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
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, timeout=60)
    except FileNotFoundError:                       # no git binary: skip with a reason instead of a collection error
        return subprocess.CompletedProcess(["git", *args], 127, b"", b"git not installed")


@pytest.mark.skipif(_git("rev-parse", "HEAD").returncode != 0, reason="no git binary or repository")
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
    # The signal also reaches the running job at once: a killed container takes the job groups with it, and for
    # SIGTERM this removes a race with the scheduler's 1 s poll (a ~2 s job could finish before the forwarded stop;
    # the forwarding itself is covered by tests/test_phase3_v3_scheduler.py).
    try:
        os.killpg(json.loads(hit.read_text())[-1]["pid"], sig)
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
    p = _audit(v2run, out, "--requeue-failed-jobs")                       # D4: no diagnosis -> refused, nothing written
    assert p.returncode == S.EXIT_REFUSED and "--requeue-diagnosis" in p.stderr
    failed = [r["job_id"] for f in (out / "sample_v3" / "scheduler" / "jobs").glob("*.json")
              for r in [json.loads(f.read_text())] if r["state"] == "FAILED"]
    others = [r["job_id"] for f in (out / "sample_v3" / "scheduler" / "jobs").glob("*.json")
              for r in [json.loads(f.read_text())] if r["state"] != "FAILED"]
    assert len(failed) == 1
    ap = tmp_path / "approval.json"
    ap.write_text(json.dumps({"diagnosis": "corrupted cache pickle; cache replaced", "approved_by": "", "jobs": failed}))
    assert _audit(v2run, out, "--requeue-failed-jobs", "--requeue-diagnosis", str(ap)).returncode == S.EXIT_REFUSED
    ap.write_text(json.dumps({"diagnosis": "x", "approved_by": "operator", "jobs": failed + others[:1]}))
    p = _audit(v2run, out, "--requeue-failed-jobs", "--requeue-diagnosis", str(ap))
    assert p.returncode == S.EXIT_REFUSED and "not a FAILED job" in p.stderr
    assert _report(out)["recompute"]["failed_jobs"] == 1                   # refusals wrote no report
    ap.write_text(json.dumps({"diagnosis": "corrupted cache pickle; cache replaced", "approved_by": "operator",
                              "jobs": failed}))
    _audit(v2run, out, "--requeue-failed-jobs", "--requeue-diagnosis", str(ap), check=0)
    rep = _report(out)
    assert rep["status"] == "COMPATIBLE" and rep["statistics"]["completion"]["budgets_complete"] == N
    assert len(rep["recompute"]["requeued_jobs"]) == 1
    jobs = [json.loads(f.read_text()) for f in (out / "sample_v3" / "scheduler" / "jobs").glob("*.json")]
    sources = [at.get("source") for j in jobs for at in j["attempts"]]
    assert sources.count("AUDIT_OPERATOR_REQUEUE") == 1
    req = [r for r in S.ledger_records(out) if r["event"] == "REQUEUE"]
    assert len(req) == 1 and req[0]["approved_by"] == "operator" and req[0]["approval_sha256"] == S.sha_file(ap)
    assert S.sha_file(out / req[0]["approval_copy"]) == S.sha_file(ap)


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


# ---------------------------------------------------------------------- D3: verified batch deadline, no retry --
def test_batch_deadline_attempts_never_count_toward_the_retry_limit(tmp_path):
    from phase3.armstore import ArmStore
    from phase3 import batch_deadline as BD
    st = ArmStore(tmp_path / "seed01__60_20_20__SOURCE__F2.json", {"x": 1}, "J", retry_limit=1)
    st.dir.mkdir(parents=True, exist_ok=True)
    closed = {"state": "ENDED", "outcome": "INTERRUPTED"}
    st._write_attempts("C0", [{**closed, "failure_class": BD.CLASS}] * 3)
    assert st.decide("C0") == (None, None)                             # three deadline kills: still runnable
    st._write_attempts("C1", [{**closed, "failure_class": "KILLED_UNATTRIBUTED"}] * 2)
    assert st.decide("C1")[0].startswith("RESOURCE_BLOCKED")           # unverified kills consume the retry


def test_batch_deadline_verification_rules(tmp_path):
    from phase3 import batch_deadline as BD
    log = tmp_path / "BATCH_DEADLINES.jsonl"
    log.write_text("\n".join([
        json.dumps({"source": "LAUNCHER", "deadline_epoch": 1000, "rc": 137, "ended_epoch": 1300}),
        json.dumps({"source": "LAUNCHER", "deadline_epoch": 2000, "rc": 137, "ended_epoch": 1500}),   # OOM, not deadline
        json.dumps({"source": "LAUNCHER", "deadline_epoch": 3000, "rc": 1, "ended_epoch": 3300}),     # not a timeout exit
        "not json",
        json.dumps({"source": "OPERATOR_FROM_LAUNCHER_LOG", "label": "v3_audit_v2", "rc": 124,
                    "ended_utc": "2026-12-08T05:04:00Z", "launcher_log_sha256": "a" * 64})]))
    e = BD.read_log(log)
    assert len(e) == 3
    assert BD.verify_scheduled({"batch_deadline_epoch": 1000}, e, 1400)["ended_epoch"] == 1300
    assert BD.verify_scheduled({"batch_deadline_epoch": 1000}, e, 999) is None       # deadline not reached
    assert BD.verify_scheduled({"batch_deadline_epoch": 2000}, e, 9999) is None      # exit before the deadline
    assert BD.verify_scheduled({"batch_deadline_epoch": 3000}, e, 9999) is None
    assert BD.verify_scheduled({}, e, 9999) is None                                 # attempt without a deadline
    assert BD.verify_legacy("2026-12-08T03:00:00+00:00", e)["label"] == "v3_audit_v2"
    assert BD.verify_legacy("2026-12-08T06:00:00+00:00", e) is None                  # started after the exit
    assert BD.verify_legacy("garbage", e) is None


@needs_cache
def test_legacy_open_attempt_closed_as_batch_deadline_with_operator_record(tmp_path, v2run):
    """Legacy OUT (pre-V3.1 producer): the open arm attempt is closed as BATCH_DEADLINE only against an operator
    record transcribed from the launcher log; the finalized TIMEOUT arm stays final."""
    out, e, t_arm, k_arm = _make_legacy_out(tmp_path, v2run)
    log = tmp_path / "BATCH_DEADLINES.jsonl"
    time.sleep(1.1)                                          # the deadline exit is after the attempt started
    log.write_text(json.dumps({"source": "OPERATOR_FROM_LAUNCHER_LOG", "label": "v3_audit_v2", "rc": 124,
                               "ended_utc": S.now(), "launcher_log_sha256": "b" * 64}) + "\n")
    p = subprocess.run([sys.executable, "-m", "phase3.checkpoint_audit", str(v2run), str(out), "--cache", str(CACHE),
                        "--sample", str(N), "--legacy-producer-commit", "528afd9e"], cwd=ROOT, capture_output=True,
                       text=True, timeout=1800, env={**ENV, "LEM2_BATCH_DEADLINE_LOG": str(log)})
    assert p.returncode == 0, p.stdout + p.stderr
    arms = out / "sample_v3" / "checkpoints" / e["dataset"].replace(":", "__", 1) / "arms"
    stem = S.stem_of(e)
    k_att = json.loads((arms / f"{stem}__{k_arm}.attempts.json").read_text())
    assert [a["failure_class"] for a in k_att] == ["BATCH_DEADLINE", None]
    assert k_att[0]["detail"]["batch_deadline"]["source"] == "OPERATOR_FROM_LAUNCHER_LOG"
    assert len(json.loads((arms / f"{stem}__{t_arm}.attempts.json").read_text())) == 1     # TIMEOUT stays final
    rep = _report(out)
    assert rep["adoption"]["batch_deadline_closed_attempts"] == [f"{stem}__{k_arm}.attempts.json"]
    assert rep["status"] == "COMPATIBLE" and rep["integrity"]["pass"]


# --------------------------------------------------- hotfix: deterministic kill points (fault injection) --
FAULT_DIR = ROOT / "tests" / "_fault"


def _kill_at(v2run, out, point, env_extra, tmp_path, nth=2):
    """Run the audit until the runner is frozen at <point> (tests/_fault/sitecustomize.py), then SIGKILL the audit
    and the job process groups together, as a container kill at the batch deadline does."""
    marker = tmp_path / f"fault_{point}.json"
    env = {**ENV, **env_extra, "LEM2_TEST_FAULT": f"{point}:{nth}:{marker}",
           "PYTHONPATH": os.pathsep.join([str(FAULT_DIR), str(ROOT)])}
    proc = subprocess.Popen([sys.executable, "-m", "phase3.checkpoint_audit", str(v2run), str(out), "--cache",
                             str(CACHE), "--sample", str(N)], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        deadline = time.time() + 600
        while not marker.exists() and time.time() < deadline and proc.poll() is None:
            time.sleep(0.05)
        assert marker.exists(), "fault point not reached: " + (proc.stdout.read() if proc.poll() is not None else "")
        m = json.loads(marker.read_text())
        os.killpg(m["pid"], signal.SIGKILL)
    finally:                                         # the audit, the scheduler and every job group go down together
        for f in tmp_path.glob("fault_*.json"):
            try:
                os.killpg(json.loads(f.read_text())["pid"], signal.SIGKILL)
            except (ProcessLookupError, ValueError, OSError):
                pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate(timeout=600)
    arms = out / "sample_v3" / "checkpoints" / DS.replace(":", "__", 1) / "arms"
    return m, arms / m["attempts_file"], arms / m["arm_file"]


@needs_cache
@pytest.mark.parametrize("verified", [True, False])
@pytest.mark.parametrize("point", ["after_start", "after_save"])
def test_deadline_kill_at_deterministic_points(tmp_path, v2run, point, verified):
    """Remote failure 2026-12-11 (test_verified_batch_deadline_kill_does_not_consume_the_retry[True]: attempts
    ['BATCH_DEADLINE'] instead of ['BATCH_DEADLINE', None]): a kill after the arm checkpoint was written but before its
    attempt was closed. That attempt finished; it must be closed from its own checkpoint, not recorded as interrupted;
    the checkpoint is reused byte-identically and no attempt is added or invented."""
    out, log = tmp_path / "out", tmp_path / "BATCH_DEADLINES.jsonl"
    dl = int(time.time())
    m, att_p, arm_p = _kill_at(v2run, out, point, {"LEM2_BATCH_DEADLINE_EPOCH": str(dl)}, tmp_path)
    at_kill = json.loads(att_p.read_text())
    assert at_kill[-1]["state"] == "STARTED" and len(at_kill) == 1
    arm_sha = S.sha_file(arm_p) if arm_p.exists() else None
    assert (arm_sha is not None) == (point == "after_save")
    log.write_text(json.dumps({"source": "LAUNCHER", "label": "v3_audit_v2", "rc": 137,
                               "deadline_epoch": dl if verified else dl + 1, "ended_epoch": int(time.time()) + 1}) + "\n")
    p = subprocess.run([sys.executable, "-m", "phase3.checkpoint_audit", str(v2run), str(out), "--cache", str(CACHE),
                        "--sample", str(N)], cwd=ROOT, capture_output=True, text=True, timeout=1800,
                       env={**ENV, "LEM2_BATCH_DEADLINE_LOG": str(log)})
    assert p.returncode == 0, p.stdout + p.stderr
    cls = "BATCH_DEADLINE" if verified else "KILLED_UNATTRIBUTED"
    att = json.loads(att_p.read_text())
    entry = json.loads(arm_p.read_text())["entry"]
    if point == "after_start":
        assert [a["failure_class"] for a in att] == [cls, None] and att[-1]["outcome"] == entry["status"]
    else:
        assert S.sha_file(arm_p) == arm_sha                                   # not recomputed
        assert len(att) == 1, att                                              # no attempt added
        a = att[0]
        assert a["state"] == "ENDED" and a["outcome"] == entry["status"]
        assert a["failure_class"] == entry["failure_class"]
        assert a["detail"]["reconciled_from_checkpoint"] == arm_p.name
        assert a["detail"]["checkpoint_sha256"] == arm_sha and a["detail"]["end_unrecorded"] is True
        assert a["detail"]["job_interruption_class"] == cls
    rep = _report(out)
    assert rep["status"] == "COMPATIBLE" and rep["integrity"]["pass"]
    assert rep["recompute"]["job_failure_classes"].get(cls, 0) == 1           # the killed job is on record
    assert all(a["state"] == "ENDED" for f in arm_p.parent.glob("*.attempts.json") for a in json.loads(f.read_text()))


IDENT = {"params_sha256": "p" * 64, "execution_version": "x", "evidence_mode": "lean"}
STEM = "seed01__60_20_20__SOURCE__F2"


def _attempts_fixture(tmp_path, att, entry_attempts, status="OK", fclass=None, arm="C0", rec_arm=None, ident=IDENT):
    arms = tmp_path / "checkpoints" / "DS" / "arms"
    arms.mkdir(parents=True)
    ap = arms / f"{STEM}__{arm}.attempts.json"
    ap.write_text(json.dumps(att))
    cp = arms / f"{STEM}__{arm}.json"
    if entry_attempts is not None:
        cp.write_text(json.dumps({"ident": ident, "arm": rec_arm or arm,
                                  "entry": {"status": status, "failure_class": fclass, "attempts": entry_attempts}}))
    return ap, cp


def test_reconcile_only_with_checkpoint_evidence_from_the_open_attempt(tmp_path):
    """Attempt identity, checkpoint identity, 'written by this attempt' and SHA-256 integrity must all hold;
    otherwise nothing is written. The end time is never taken from a file mtime."""
    from phase3.attempt_reconcile import ENDED_UTC_SOURCE, reconcile_attempt
    opened = {"attempt": 1, "state": "STARTED", "job_id": "J", "started_utc": "2026-12-11T00:00:00+00:00"}
    ap, cp = _attempts_fixture(tmp_path / "a", [opened], {"n": 1, "classes": [None]})
    os.utime(cp, (0, 0))                                               # a misleading mtime (1970) must not be used
    assert reconcile_attempt(ap, "J", "BATCH_DEADLINE") == cp.name
    a = json.loads(ap.read_text())
    assert len(a) == 1 and a[0]["state"] == "ENDED" and a[0]["outcome"] == "OK" and a[0]["failure_class"] is None
    d = a[0]["detail"]
    assert d["checkpoint_sha256"] == S.sha_file(cp) and d["end_unrecorded"] and d["ended_utc_source"] == ENDED_UTC_SOURCE
    assert not a[0]["ended_utc"].startswith("1970") and "mtime" not in json.dumps(a)
    before = ap.read_bytes()
    assert reconcile_attempt(ap, "J", "X") is None and ap.read_bytes() == before        # closed: never rewritten

    retried = [{"attempt": 1, "state": "ENDED", "failure_class": "BATCH_DEADLINE"}, {**opened, "attempt": 2}]
    ok2 = _attempts_fixture(tmp_path / "ok2", retried, {"n": 2, "classes": ["BATCH_DEADLINE", None]})
    assert reconcile_attempt(ok2[0], "J") and json.loads(ok2[0].read_text())[0]["failure_class"] == "BATCH_DEADLINE"
    tmo = _attempts_fixture(tmp_path / "t", [opened], {"n": 1, "classes": [None]},
                            status="RESOURCE_BLOCKED: TIMEOUT>3600s", fclass="ARM_TIMEOUT")
    assert reconcile_attempt(tmo[0], "J")
    assert json.loads(tmo[0].read_text())[0]["failure_class"] == "ARM_TIMEOUT"           # finalized as it was

    cases = {
        "no checkpoint (really interrupted)": dict(att=[opened], summ=None),
        "checkpoint of an earlier attempt": dict(att=retried, summ={"n": 1, "classes": [None]}),
        "earlier history differs": dict(att=retried, summ={"n": 2, "classes": ["KILLED_UNATTRIBUTED", None]}),
        "checkpoint taken after close": dict(att=[opened], summ={"n": 1, "classes": ["X"]}),
        "attempt of another job": dict(att=[opened], summ={"n": 1, "classes": [None]}, job="K"),
        "attempt numbering broken": dict(att=[{**opened, "attempt": 3}], summ={"n": 1, "classes": [None]}),
        "checkpoint of another arm": dict(att=[opened], summ={"n": 1, "classes": [None]}, rec_arm="C1"),
        "checkpoint without run identity": dict(att=[opened], summ={"n": 1, "classes": [None]}, ident={}),
        "already closed": dict(att=[{**opened, "state": "ENDED", "failure_class": "OPERATOR_INTERRUPT"}],
                               summ={"n": 1, "classes": [None]}),
    }
    for name, c in cases.items():
        ap2, _ = _attempts_fixture(tmp_path / name.replace(" ", "_"), c["att"], c["summ"], rec_arm=c.get("rec_arm"),
                                   ident=c.get("ident", IDENT))
        before = ap2.read_bytes()
        assert reconcile_attempt(ap2, c.get("job", "J"), "BATCH_DEADLINE") is None and ap2.read_bytes() == before, name

    bad, _ = _attempts_fixture(tmp_path / "malformed", ["x", {**opened, "attempt": 2}], {"n": 2, "classes": [None, None]})
    assert reconcile_attempt(bad, "J") is None                                            # refused, no crash
    ro, _ = _attempts_fixture(tmp_path / "readonly", [opened], {"n": 1, "classes": [None]})
    before = ro.read_bytes()
    ro.parent.chmod(0o555)
    try:
        if not os.access(ro.parent, os.W_OK):                                             # (root ignores modes)
            assert reconcile_attempt(ro, "J") is None and ro.read_bytes() == before      # write failed: not closed
    finally:
        ro.parent.chmod(0o755)

    ap3, cp3 = _attempts_fixture(tmp_path / "otherrun", [opened], {"n": 1, "classes": [None]})
    (cp3.parent / f"{STEM}__C1.json").write_text(json.dumps({"ident": {**IDENT, "params_sha256": "q" * 64},
                                                             "arm": "C1", "entry": {"status": "OK"}}))
    before = ap3.read_bytes()
    assert reconcile_attempt(ap3, "J") is None and ap3.read_bytes() == before            # sibling of another run
    (cp3.parent / f"{STEM}__C1.json").write_text(json.dumps({"ident": IDENT, "arm": "C1", "entry": {"status": "OK"}}))
    assert reconcile_attempt(ap3, "J") == cp3.name                                        # same run: accepted


@needs_cache
def test_legacy_operator_interrupt_uses_no_retry_and_needs_no_deadline_record(tmp_path, v2run):
    """The 12/08 remote state: the open arm was already closed ENDED / OPERATOR_INTERRUPT by the 528afd9e runner on
    SIGTERM. No STARTED attempt remains, so no deadline record is needed and none is created; OPERATOR_INTERRUPT is
    not retryable, so the arm is simply run again as attempt 2 and nothing is final."""
    out, e, t_arm, k_arm = _make_legacy_out(tmp_path, v2run)
    arms = out / "sample_v3" / "checkpoints" / e["dataset"].replace(":", "__", 1) / "arms"
    stem = S.stem_of(e)
    kp = arms / f"{stem}__{k_arm}.attempts.json"
    att = json.loads(kp.read_text())
    assert att[-1]["state"] == "STARTED"
    att[-1].update(state="ENDED", ended_utc="2026-12-08T05:00:00+00:00", outcome="INTERRUPTED",
                   failure_class="OPERATOR_INTERRUPT")
    kp.write_text(json.dumps(att))
    assert not (out / "BATCH_DEADLINES.jsonl").exists()
    _audit(v2run, out, "--legacy-producer-commit", "528afd9e", check=0)
    after = json.loads(kp.read_text())
    assert [a["failure_class"] for a in after] == ["OPERATOR_INTERRUPT", None]
    assert after[0] == att[0]                                          # the original record is kept byte-for-byte
    assert json.loads((arms / f"{stem}__{k_arm}.json").read_text())["entry"]["status"] == "OK"
    assert not (out / "BATCH_DEADLINES.jsonl").exists()                # nothing invented to complete the procedure
    rep = _report(out)
    assert rep["adoption"]["batch_deadline_closed_attempts"] == [] and rep["adoption"]["reconciled_legacy_attempts"] == []
    assert rep["status"] == "COMPATIBLE" and rep["integrity"]["pass"]


@needs_cache
def test_legacy_attempt_left_open_after_its_checkpoint_is_reconciled(tmp_path, v2run):
    """Pre-V3.1 OUT: the runner was killed between ArmStore.save and ArmStore.end of the finalized TIMEOUT arm.
    Adoption closes that attempt from its checkpoint as the timeout it was (no recompute, no retry, no new attempt)."""
    out, e, t_arm, k_arm = _make_legacy_out(tmp_path, v2run)
    arms = out / "sample_v3" / "checkpoints" / e["dataset"].replace(":", "__", 1) / "arms"
    stem = S.stem_of(e)
    t_file = arms / f"{stem}__{t_arm}.json"
    ap = arms / f"{stem}__{t_arm}.attempts.json"
    entry = json.loads(t_file.read_text())["entry"]
    att = json.loads(ap.read_text())
    assert len(att) == 1
    att[-1] = {k: v for k, v in att[-1].items() if k not in ("ended_utc", "outcome", "failure_class", "detail")}
    att[-1]["state"] = "STARTED"                                    # exactly what a kill after save leaves behind
    ap.write_text(json.dumps(att))
    sha = S.sha_file(t_file)
    _audit(v2run, out, "--legacy-producer-commit", "528afd9e", check=0)
    after = json.loads(ap.read_text())
    assert len(after) == 1 and after[0]["state"] == "ENDED"
    assert after[0]["outcome"] == entry["status"] and after[0]["failure_class"] == entry["failure_class"]
    assert after[0]["detail"]["reconciled_from_checkpoint"] == t_file.name
    assert after[0]["detail"]["job_interruption_class"] == "PRE_V31_UNRECORDED"
    assert S.sha_file(t_file) == sha                                # finalized TIMEOUT reused, never retried
    k_att = json.loads((arms / f"{stem}__{k_arm}.attempts.json").read_text())
    assert [a["failure_class"] for a in k_att] == ["INTERRUPTED_UNCLASSIFIED", None]   # truly interrupted: unchanged
    rep = _report(out)
    assert rep["adoption"]["reconciled_legacy_attempts"] == [t_file.name]
    assert rep["status"] == "COMPATIBLE" and rep["integrity"]["pass"]


def test_git_is_available_where_acceptance_requires_it():
    """The V3.1 acceptance image ships git (docker/phase3/Dockerfile.v31); the launcher's acceptance stage sets
    LEM2_REQUIRE_GIT=1 so that the fingerprint / equivalence checks can never be skipped silently there."""
    if os.environ.get("LEM2_REQUIRE_GIT") != "1":
        pytest.skip("LEM2_REQUIRE_GIT not set (only the remote acceptance stage requires git)")
    assert _git("rev-parse", "HEAD").returncode == 0, _git("rev-parse", "HEAD").stderr
