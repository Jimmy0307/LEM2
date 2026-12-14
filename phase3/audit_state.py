"""V3.1 non-destructive, resumable checkpoint-audit state (replaces the delete-and-recompute scratch lifecycle).

Audit OUT layout (OUT is disjoint from the read-only V2 run; nothing below is ever deleted by the audit):
  AUDIT_SAMPLE_MANIFEST.json   the sample, frozen on first use: seed, pool hash, ordered budgets with V2 file SHA-256.
                               Every later invocation re-derives the sample and must match it exactly (never resampled,
                               never replaced, timed-out budgets stay in the sample).
  AUDIT_ATTEMPTS.jsonl         append-only invocation ledger: START / END, ENDED_UNRECORDED for an invocation that
                               was killed (e.g. the 24 h batch deadline) before it could write its END record,
                               COMPUTE_BEGIN (compute fingerprint) when an invocation passed every check and starts
                               to compute, and REQUEUE when the operator re-queued FAILED budget jobs. A refused or
                               status-only invocation leaves only START / END (it never poisons R3).
  LEGACY_STATE_INVENTORY.json  first V3.1 invocation over an OUT written by the pre-V3.1 audit: SHA-256 of every file.
  AUDIT_INTEGRITY.json         after every invocation: adopted arm / budget checkpoints byte-identical, attempt
                               histories append-only (an attempt left STARTED may only be closed).
  budget_evidence/*.json       per-budget V2/V3 comparison, written as soon as that budget is complete.
  sample_v2/ sample_v3/        sampled V2 copies / the V3 run directory (runner + scheduler layout).
  history/<attempt>/           copies of the previous report files before they are rewritten.

Compatibility rules for reusing existing V3 results (anything else is refused; use a new OUT):
  R1 sample identity     the persisted manifest (or, for a legacy OUT, its RECOMPUTE_PROGRESS file list as a prefix)
                         equals the deterministic sample of the current V2 inventory, V2 file hashes included.
  R2 run identity        sample_v3/RUN_MANIFEST.json: params / scientific params / prereg / execution version /
                         evidence mode equal this code's; execution mode and contract SHA-256 equal this invocation's.
                         Existing checkpoints without a RUN_MANIFEST.json are refused; no runner may still be
                         writing sample_v3 (an orphan of an earlier audit is detected in /proc and refused).
  R3 compute identity    every producer of existing results has the same compute fingerprint as this code (SHA-256
                         of the frozen sources, the frozen source metadata and the Phase 3 compute modules; raw
                         bytes, so a CRLF checkout is refused rather than silently accepted). A legacy OUT has no producer record,
                         so the operator must declare its commit (--legacy-producer-commit), which must be listed in
                         KNOWN_PRODUCER_FINGERPRINTS with this code's fingerprint. A fingerprint listed in
                         DECLARED_EQUIVALENCES (DEFECT-V31-01 loader path fix) counts as this code's.
  R4 arm identity        every arm checkpoint belongs to a sampled budget and carries this code's parameter identity
                         (layout / budget features are verified again by the runner when it loads the arm).
  R5 budget identity     every budget checkpoint belongs to the sample, is complete, and has this code's identity,
                         including the contract SHA-256 and execution mode of this invocation.
Batch deadline (decision D3): an arm attempt interrupted by a verified batch deadline is closed as BATCH_DEADLINE
and does not consume the arm retry (phase3.batch_deadline); for a legacy OUT, attempts the pre-V3.1 producer left
open are closed that way only against an operator record transcribed from the launcher log.
Finalized outcomes are reused, never retried: an arm stored as RESOURCE_BLOCKED (TIMEOUT, cap, retry limit) is loaded
from its checkpoint by the runner exactly like an OK arm.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import random
import shutil
import socket
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import config as C
from .armstore import atomic_json, failure_class
from .exec_config import EXECUTION_VERSION, param_hashes

MANIFEST = "AUDIT_SAMPLE_MANIFEST.json"
ATTEMPTS = "AUDIT_ATTEMPTS.jsonl"
LEGACY_INVENTORY = "LEGACY_STATE_INVENTORY.json"
INTEGRITY = "AUDIT_INTEGRITY.json"
REPORT_FILES = ("CHECKPOINT_AUDIT.json", "CHECKPOINT_INVENTORY.csv", "RECOMPUTE_PROGRESS.json", INTEGRITY,
                "RESUME_TEST.json", "sample_v3/RUN_LOG.json")
EXIT_REFUSED = 2
COMPUTE_GLOBS = ("roughset/**/*.py", "fedrs/**/*.py", "harness/**/*.py", "phase3/config.py", "phase3/controls.py",
                 "phase3/runner.py", "phase3/loader.py", "phase3/orderings.py", "phase3/evidence.py",
                 "phase3/parity.py", "phase3/exec_config.py", "phase3/armstore.py", "phase3/resources.py",
                 "phase3/fast/*.py", "v4/*.py", "phase3/data/FROZEN_SOURCES_186.json")
# Commits whose compute fingerprint was verified locally (tests/test_phase3_v31_audit_recovery.py recomputes it from
# git for every entry). 528afd9e is the remote audit commit that produced the 2026-12-07/08 partial audit.
V3_COMPUTE_FINGERPRINT = "db0cbf67f0f23f8ad1c4eaa2d6abd1497fc78cdc3a8d4b885eaa2a5a75645b32"
KNOWN_PRODUCER_FINGERPRINTS = {
    "d3d772dbe1d7bc4038a1ca3d5d1e32568c20ad7a": V3_COMPUTE_FINGERPRINT,     # accepted local baseline
    "31e063d32ed38c81689dfbe19ff7e3a4d4dd2ece": V3_COMPUTE_FINGERPRINT,     # pushed V3
    "528afd9e6c411ea86e0718fa99b1edf4c87c26fa": V3_COMPUTE_FINGERPRINT,     # remote audit fix (partial audit producer)
}
# DEFECT-V31-01 (decision D2, option A). The only compute-source change between the V3 producers above and this code
# is the loader cache-path fix in phase3/loader.py (two lines: Path.with_suffix(ext) -> with_name(name + ext)). For a
# dataset name without a '.' both build the same path; a dotted name failed to load (FileNotFoundError) before the
# fix, so no pre-fix result exists for it. Results of the pre-fix fingerprint are therefore declared compute-
# equivalent; tests/test_phase3_v31_defect_dotted_cache.py verifies from git that the pre-fix commit and this tree
# differ in exactly that change, and that the path is unchanged for every dataset name without a dot.
V31_COMPUTE_FINGERPRINT = "5012baf2f47ac7477de7783620cb0e79301f451b58dbd88267d6f2d1552fbde1"
DEFECT_V31_01_PRE_FIX_COMMIT = "95d908a6fa3fa02d9dde6cd60c8f1fbbcd3a7bfc"
DECLARED_EQUIVALENCES = {
    V3_COMPUTE_FINGERPRINT: {"equivalent_to": V31_COMPUTE_FINGERPRINT, "change": "DEFECT-V31-01 loader cache path",
                              "files": ("phase3/loader.py",), "pre_fix_commit": DEFECT_V31_01_PRE_FIX_COMMIT},
}


def fingerprint_compatible(producer: str, current: str) -> bool:
    """R3: identical compute fingerprint, or a declared and tested equivalence (DECLARED_EQUIVALENCES)."""
    if producer == current:
        return True
    eq = DECLARED_EQUIVALENCES.get(producer)
    return bool(eq and eq["equivalent_to"] == current)
INTERRUPTED_CLASSES = {"OPERATOR_INTERRUPT", "INTERRUPTED_UNCLASSIFIED", "KILLED_UNATTRIBUTED", "OOM_KILLED",
                       "MEMORY_GUARD_KILLED", "JOB_TIMEOUT", "BATCH_DEADLINE"}


class AuditRefused(SystemExit):
    """An existing audit state violates a compatibility rule; refused before any computation or report write
    (exit code EXIT_REFUSED; only the ledger START / END records of the refused invocation are appended)."""

    def __init__(self, msg):
        super().__init__(EXIT_REFUSED)
        self.msg = f"audit refused: {msg}"

    def __str__(self):
        return self.msg


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------ compute identity --
def compute_fingerprint(repo: Path, reader=None, names=None) -> str:
    """SHA-256 over (path, SHA-256(bytes)) of the compute sources. reader/names let tests evaluate a git commit."""
    repo = Path(repo)
    if names is None:
        names = sorted({p.relative_to(repo).as_posix() for g in COMPUTE_GLOBS for p in repo.glob(g)
                        if "__pycache__" not in p.parts})
    reader = reader or (lambda n: (repo / n).read_bytes())
    h = hashlib.sha256()
    for n in names:
        h.update(n.encode() + b"\0" + hashlib.sha256(reader(n)).hexdigest().encode() + b"\n")
    return h.hexdigest()


def code_commit(repo: Path) -> str:
    env = os.environ.get("LEM2_COMMIT", "")
    if env:
        return env
    try:
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
        return head + ("+dirty" if head and dirty else "")
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------------------------------------------- the sample --
def budget_id(entry) -> str:
    return f'{entry["dataset"]}|{entry["seed"]}|{entry["protocol"]}|{entry["ordering"]}|{entry["budget"]}'


def derive_sample(run: Path, rows, seed: int, n: int) -> dict:
    """The deterministic sample of the pre-V3.1 audit (same pool order, same RNG call), with identities and hashes."""
    pool = [r for r in rows if r.get("verdict") == "COMPATIBLE_V2"]
    picked = random.Random(seed).sample(pool, min(n, len(pool)))
    pool_sha = hashlib.sha256("\n".join(r["file"] for r in pool).encode()).hexdigest()
    return manifest_for(run, [r["file"] for r in picked], seed, n, len(pool), pool_sha)


def sample_entry(run: Path, file: str) -> dict:
    rec = json.loads((run / file).read_text())
    return {"file": file, "v2_sha256": sha_file(run / file), "dataset": rec["dataset"], "seed": int(rec["seed"]),
            "protocol": rec["protocol"], "ordering": rec["ordering"], "budget": rec["budget"], "k": rec.get("k"),
            "budget_status": rec.get("budget_status"), "evidence_mode": rec.get("evidence_mode"),
            "params_sha256": rec.get("params_sha256"),
            "v2_arm_status": {a: e.get("status") for a, e in sorted(rec.get("controls", {}).items())}}


def manifest_for(run: Path, files, seed=None, n=None, pool_size=None, pool_sha="", evidence=None) -> dict:
    entries = [sample_entry(run, f) for f in files]
    ev = evidence or (Counter(e["evidence_mode"] for e in entries).most_common(1)[0][0] if entries else "none")
    return {"sample_seed": seed, "sample_size_requested": n if n is not None else len(entries),
            "pool_size": pool_size, "pool_sha256": pool_sha, "evidence_mode": ev,
            "params_sha256": param_hashes()["params_sha256"], "budgets": entries}


def _sample_view(m):
    return {k: m[k] for k in ("sample_seed", "sample_size_requested", "pool_size", "pool_sha256", "evidence_mode")} | {
        "budgets": [(e["file"], e["v2_sha256"]) for e in m["budgets"]]}


def verify_sample(out: Path, fresh: dict) -> dict:
    """R1 without writing: the stored manifest (if any) equals the re-derived sample; returns the sample to use."""
    p = out / MANIFEST
    if p.exists():
        stored = json.loads(p.read_text())
        if _sample_view(stored) != _sample_view(fresh):
            raise AuditRefused(f"{MANIFEST} does not match the sample re-derived from the V2 run (R1); the V2 run or the "
                               f"sampling parameters changed - the sample is never replaced")
        return stored
    return fresh


def load_or_freeze_sample(out: Path, fresh: dict, attempt_id: str) -> dict:
    p = out / MANIFEST
    if p.exists():
        stored = json.loads(p.read_text())
        if _sample_view(stored) != _sample_view(fresh):
            raise AuditRefused(f"{MANIFEST} does not match the sample re-derived from the V2 run (R1); the V2 run or the "
                               f"sampling parameters changed - the sample is never replaced")
        return stored
    atomic_json(p, {**fresh, "frozen_utc": now(), "frozen_by_attempt": attempt_id})
    return json.loads(p.read_text())


def legacy_state(out: Path) -> bool:
    """An OUT written by the pre-V3.1 audit (scratch dirs / progress file but no frozen sample manifest)."""
    return not (out / MANIFEST).exists() and any((out / n).exists() for n in ("sample_v3", "sample_v2",
                                                                               "RECOMPUTE_PROGRESS.json"))


def reconcile_legacy_attempts(out: Path) -> list:
    """Hotfix 2026-12-11: open attempts the pre-V3.1 runner left behind although their arm checkpoint was written
    (killed between ArmStore.save and ArmStore.end) are closed from that checkpoint (phase3.attempt_reconcile)."""
    from .attempt_reconcile import reconcile_tree
    if not (out / LEGACY_INVENTORY).exists():
        return []
    return reconcile_tree(out / "sample_v3", job_id="", kill_class="PRE_V31_UNRECORDED")


def close_legacy_deadline_attempts(out: Path, entries: list) -> list:
    """D3 for an OUT adopted from the pre-V3.1 audit: arm attempts its runner left open (no job id) are closed as
    BATCH_DEADLINE when batch_deadline.verify_legacy verifies them; anything else is left for the runner, which
    closes it as INTERRUPTED_UNCLASSIFIED (retry consumed). Attempt histories are only closed, never rewritten."""
    from . import batch_deadline as BD
    if not (out / LEGACY_INVENTORY).exists():
        return []
    closed = []                     # attempts whose checkpoint was already written are reconciled first (hotfix)
    for p in sorted((out / "sample_v3").glob("checkpoints/*/arms/*.attempts.json")):
        att = json.loads(p.read_text())
        if not att or att[-1]["state"] != "STARTED" or att[-1].get("job_id"):
            continue
        ev = BD.verify_legacy(att[-1].get("started_utc"), entries)
        if ev:
            att[-1].update(state="ENDED", ended_utc=now(), outcome="INTERRUPTED", failure_class=BD.CLASS,
                           detail={"batch_deadline": ev, "closed_by": "V3.1 legacy adoption"})
            atomic_json(p, att)
            closed.append(p.name)
    return closed


def check_legacy_progress(out: Path, fresh: dict):
    """R1 for a legacy OUT: the files its progress record names are a prefix of the deterministic sample."""
    p = out / "RECOMPUTE_PROGRESS.json"
    if not p.exists():
        return []
    runs = json.loads(p.read_text()).get("runs", [])
    files = [r["file"] for r in runs]
    expect = [e["file"] for e in fresh["budgets"]][:len(files)]
    if files != expect:
        raise AuditRefused("legacy RECOMPUTE_PROGRESS.json lists budgets that are not the deterministic sample (R1)")
    return files


def check_producer(declared: str, fingerprint: str):
    """R3 for a legacy OUT."""
    if not declared:
        raise AuditRefused("this OUT was written by the pre-V3.1 audit; declare its producer commit with "
                           "--legacy-producer-commit (R3) or use a new OUT")
    full = next((c for c in KNOWN_PRODUCER_FINGERPRINTS if c.startswith(declared)), None) if len(declared) >= 8 else None
    if full is None:
        raise AuditRefused(f"producer commit {declared!r} is not a known compute-equivalent producer (R3)")
    known = KNOWN_PRODUCER_FINGERPRINTS[full]
    if not fingerprint_compatible(known, fingerprint):
        raise AuditRefused(f"producer {full[:8]} compute fingerprint {known} differs from this code's {fingerprint} (R3)")
    return full


def _copy_verified(src: Path, dst: Path):
    """Copy via tmp + rename; an existing copy must be byte-identical to its source."""
    if dst.exists():
        if sha_file(dst) != sha_file(src):
            raise AuditRefused(f"sample_v2 copy {dst.name} differs from the V2 run (R1)")
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".copy.tmp")
    shutil.copy2(src, tmp)
    if sha_file(tmp) != sha_file(src):
        raise AuditRefused(f"copy of {src.name} is not byte-identical (R1)")
    tmp.replace(dst)
    return True


def check_v2_sources(run: Path, out: Path, manifest: dict):
    """R1 without writing: every sampled V2 file still has its frozen hash and every existing copy matches."""
    for e in manifest["budgets"]:
        src, dst = run / e["file"], out / "sample_v2" / e["file"]
        if sha_file(src) != e["v2_sha256"]:
            raise AuditRefused(f"V2 checkpoint {e['file']} changed since the sample was frozen (R1)")
        if dst.exists() and sha_file(dst) != e["v2_sha256"]:
            raise AuditRefused(f"sample_v2 copy of {e['file']} differs from the V2 run (R1)")
        for ev in src.parent.glob(Path(e["file"]).stem + "__*.parquet"):
            d = dst.parent / ev.name
            if d.exists() and sha_file(d) != sha_file(ev):
                raise AuditRefused(f"sample_v2 evidence copy {ev.name} differs from the V2 run (R1)")


def stage_v2_copies(run: Path, out: Path, manifest: dict) -> dict:
    """Copy each sampled V2 checkpoint and its evidence parquet once (atomic, verified); existing copies must match."""
    check_v2_sources(run, out, manifest)
    copied = verified = 0
    for e in manifest["budgets"]:
        src, dst = run / e["file"], out / "sample_v2" / e["file"]
        for ev in sorted(src.parent.glob(Path(e["file"]).stem + "__*.parquet")):
            _copy_verified(ev, dst.parent / ev.name)
        if _copy_verified(src, dst):
            copied += 1
        else:
            verified += 1
    return {"copied": copied, "verified_existing": verified}


# ------------------------------------------------------------------------------------------- V3 state provenance --
def expected_run_meta(contract_sha: str, remote: bool, evidence: str) -> dict:
    h = param_hashes()
    return {"params_sha256": h["params_sha256"], "scientific_params_sha256": h["scientific_params_sha256"],
            "prereg_version": C.PREREG_VERSION, "execution_version": EXECUTION_VERSION, "evidence_mode": evidence,
            "execution": "REMOTE" if remote else "LOCAL_SMOKE", "contract_sha256": contract_sha}


def stem_of(e) -> str:
    return f'seed{int(e["seed"]):02d}__{e["protocol"]}__{e["ordering"]}__{e["budget"]}'


def check_v3_state(v3: Path, manifest: dict, run_meta: dict) -> dict:
    """R2, R4, R5 over an existing V3 run directory. Returns counts; raises AuditRefused on any violation."""
    if not v3.exists():
        return {"run_manifest": "ABSENT", "arm_files": 0, "budget_files": 0}
    live = live_runners(v3)
    if live:
        raise AuditRefused(f"runner processes are still writing sample_v3 (pids {live}); stop them first (R2)")
    mf = v3 / "RUN_MANIFEST.json"
    if not mf.exists() and any(v3.glob("checkpoints/**/*.json")):
        raise AuditRefused("sample_v3 has checkpoints but no RUN_MANIFEST.json: provenance unknown (R2)")
    if mf.exists():
        rec = json.loads(mf.read_text())
        bad = {k: rec.get(k) for k, v in run_meta.items() if rec.get(k) != v}
        if bad:
            raise AuditRefused(f"sample_v3/RUN_MANIFEST.json differs from this invocation (R2): {bad}")
    stems = {(e["dataset"].replace(":", "__", 1), stem_of(e)) for e in manifest["budgets"]}
    ident = {k: run_meta[k] for k in ("params_sha256", "scientific_params_sha256", "evidence_mode", "prereg_version",
                                      "execution_version")}
    n_arm = n_budget = 0
    for p in sorted(v3.glob("checkpoints/*/arms/*.json")):
        if p.name.endswith(".attempts.json"):
            continue
        stem = p.name.rsplit("__", 1)[0]
        if (p.parent.parent.name, stem) not in stems:
            raise AuditRefused(f"arm checkpoint {p.name} does not belong to the frozen sample (R4)")
        got = json.loads(p.read_text()).get("ident", {})
        bad = {k: got.get(k) for k, v in ident.items() if got.get(k) != v}
        if bad:
            raise AuditRefused(f"arm checkpoint {p.name} has a different identity (R4): {bad}")
        n_arm += 1
    for p in sorted(v3.glob("checkpoints/*/*.json")):
        if (p.parent.name, p.stem) not in stems:
            raise AuditRefused(f"budget checkpoint {p.name} does not belong to the frozen sample (R5)")
        rec = json.loads(p.read_text())
        want = {**ident, "contract_sha256": run_meta["contract_sha256"], "execution": run_meta["execution"]}
        bad = {k: rec.get(k) for k, v in want.items() if rec.get(k) != v}
        if not rec.get("complete") or bad:
            raise AuditRefused(f"budget checkpoint {p.name} incomplete or of another identity (R5): {bad}")
        n_budget += 1
    return {"run_manifest": "MATCH" if mf.exists() else "ABSENT", "arm_files": n_arm, "budget_files": n_budget,
            "temp_files": sorted(p.relative_to(v3).as_posix() for p in v3.glob("checkpoints/**/*.tmp"))}


def live_runners(v3: Path) -> list:
    """PIDs of live processes whose command line writes into v3 (phase3 runner / stage profiler --out v3)."""
    pids, target = [], str(v3.resolve())
    for d in Path("/proc").glob("[0-9]*"):
        try:
            argv = (d / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        args = [x.decode("utf-8", "replace") for x in argv if x]
        if int(d.name) == os.getpid() or not any(m in args for m in ("phase3.runner", "phase3.stage_profile")):
            continue
        if any(Path(args[i + 1]).resolve().as_posix() == target for i, x in enumerate(args[:-1]) if x == "--out"):
            pids.append(int(d.name))
    return sorted(pids)


def tree_inventory(root: Path, subdirs) -> dict:
    out = {}
    for d in subdirs:
        base = root / d
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file():
                out[p.relative_to(root).as_posix()] = {"sha256": sha_file(p), "bytes": p.stat().st_size}
    return out


def integrity_snapshot(v3: Path) -> dict:
    snap = {"checkpoints": {}, "attempts": {}}
    for p in sorted(v3.glob("checkpoints/**/*.json")):
        rel = p.relative_to(v3).as_posix()
        if p.name.endswith(".attempts.json"):
            snap["attempts"][rel] = json.loads(p.read_text())
        else:
            snap["checkpoints"][rel] = sha_file(p)
    return snap


def verify_integrity(before: dict, after: dict) -> dict:
    changed = [f for f, h in before["checkpoints"].items() if after["checkpoints"].get(f) != h]
    rewritten = []
    for f, att in before["attempts"].items():
        new = after["attempts"].get(f, [])
        ok = len(new) >= len(att)
        for old, cur in zip(att, new):
            if old.get("state") == "STARTED":          # an open attempt may only be closed, never rewritten
                ok &= all(cur.get(k) == v for k, v in old.items() if k != "state")
            else:
                ok &= cur == old
        if not ok:
            rewritten.append(f)
    return {"checkpoints_before": len(before["checkpoints"]), "checkpoints_changed": changed,
            "attempt_histories_before": len(before["attempts"]), "attempt_histories_rewritten": rewritten,
            "pass": not changed and not rewritten}


# ------------------------------------------------------------------------------------------------ budget states --
def arm_outcome(entry) -> str:
    st = entry.get("status", "")
    return "OK" if st == "OK" else (entry.get("failure_class") or failure_class(st) or "OTHER")


def budget_states(v3: Path, manifest: dict) -> list:
    out = []
    for e in manifest["budgets"]:
        ds = e["dataset"].replace(":", "__", 1)
        stem = stem_of(e)
        bpath = v3 / "checkpoints" / ds / f"{stem}.json"
        arms_dir = v3 / "checkpoints" / ds / "arms"
        expected = list(C.CONTROLS_BY_ORDERING[e["ordering"]]) if e.get("budget_status") == "APPLICABLE" else []
        arms, attempts = {}, {}
        for arm in expected:
            p = arms_dir / f"{stem}__{arm}.json"
            if p.exists():
                ent = json.loads(p.read_text())["entry"]
                arms[arm] = {"outcome": arm_outcome(ent), "status": ent.get("status"),
                             "seconds": ent.get("seconds"), "peak_rss_mb": ent.get("peak_rss_mb")}
            ap = arms_dir / f"{stem}__{arm}.attempts.json"
            if ap.exists():
                attempts[arm] = json.loads(ap.read_text())
        complete = bpath.exists() and json.loads(bpath.read_text()).get("complete", False)
        state = "COMPLETE" if complete else ("PARTIAL" if arms or attempts else "NOT_STARTED")
        out.append({"budget_id": budget_id(e), "file": e["file"], "state": state, "arms_expected": len(expected),
                    "arms_recorded": len(arms), "arms": arms,
                    "attempts": {a: [{k: x.get(k) for k in ("attempt", "state", "outcome", "failure_class",
                                                             "started_utc", "ended_utc", "job_id")} for x in v]
                                 for a, v in attempts.items()}})
    return out


# ----------------------------------------------------------------------------------------- per-budget evidence --
def evidence_path(out: Path, e) -> Path:
    return out / "budget_evidence" / (hashlib.sha1(e["file"].encode()).hexdigest()[:10] + "__"
                                      + e["dataset"].replace(":", "__", 1) + "__" + stem_of(e) + ".json")


def persist_budget_evidence(out: Path, e, attempt_id: str) -> dict | None:
    """Compare one complete budget (V2 copy vs V3) and persist it; an identical existing record is kept as is."""
    from .compare_v2_v3 import compare_budget
    p2, p3 = out / "sample_v2" / e["file"], out / "sample_v3" / e["file"]
    if not (p2.exists() and p3.exists()):
        return None
    h2, h3 = sha_file(p2), sha_file(p3)
    dst = evidence_path(out, e)
    if dst.exists():
        old = json.loads(dst.read_text())
        if old.get("v2_sha256") == h2 and old.get("v3_sha256") == h3:
            return old
        n = len(list(dst.parent.glob(dst.stem + ".superseded.*.json")))
        shutil.copy2(dst, dst.with_name(f"{dst.stem}.superseded.{n + 1}.json"))
    counts, table, succ, mism = compare_budget(e["file"], p2, p3)
    v3rec = json.loads(p3.read_text())
    rec = {"budget_id": budget_id(e), "file": e["file"], "v2_sha256": h2, "v3_sha256": h3,
           "compare": dict(counts), "fields_compared": sum(t["compared"] for t in table),
           "field_differences": sum(t["different"] for t in table), "field_table": table,
           "success_set_changes": succ, "mismatches": mism,
           "v2_arm_status": e.get("v2_arm_status", {}),
           "v3_arm_status": {a: x.get("status") for a, x in sorted(v3rec.get("controls", {}).items())},
           "v3_parity": v3rec.get("parity", {}), "written_utc": now(), "attempt_id": attempt_id}
    atomic_json(dst, rec)
    return rec


# ---------------------------------------------------------------------------------------- ledger, lock, history --
class AuditLock:
    """Exclusive lock on OUT: a second audit invocation on the same OUT is refused (duplicate-job prevention)."""

    def __init__(self, out: Path):
        self.path = out / "AUDIT.lock"
        self.fh = None

    def __enter__(self):
        self.fh = open(self.path, "a+")
        try:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.seek(0)
            holder = self.fh.read().strip()
            self.fh.close()
            raise AuditRefused(f"another audit invocation holds {self.path} ({holder})")
        self.fh.seek(0)
        self.fh.truncate()
        self.fh.write(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "since": now()}))
        self.fh.flush()
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        self.fh.close()


def ledger_records(out: Path) -> list:
    p = out / ATTEMPTS
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def append_ledger(out: Path, rec: dict):
    with open(out / ATTEMPTS, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def start_attempt(out: Path, info: dict) -> str:
    recs = ledger_records(out)
    ended = {r["attempt_id"] for r in recs if r["event"] in ("END", "ENDED_UNRECORDED")}
    for r in recs:
        if r["event"] == "START" and r["attempt_id"] not in ended:
            append_ledger(out, {"event": "ENDED_UNRECORDED", "attempt_id": r["attempt_id"], "detected_utc": now(),
                                "note": "no END record: the invocation was killed (e.g. batch deadline) or crashed"})
    n = sum(1 for r in recs if r["event"] == "START") + 1
    aid = f"a{n:03d}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{os.getpid()}"
    append_ledger(out, {"event": "START", "attempt_id": aid, "utc": now(), "pid": os.getpid(),
                        "host": socket.gethostname(), **info})
    return aid


def producer_fingerprints(out: Path) -> set:
    """Fingerprints of invocations that computed (COMPUTE_BEGIN); refused / status-only invocations do not count."""
    return {r.get("compute_fingerprint") for r in ledger_records(out) if r["event"] == "COMPUTE_BEGIN"} - {None}


def archive_reports(out: Path, attempt_id: str) -> list:
    saved = []
    for n in REPORT_FILES:
        p = out / n
        if p.exists():
            d = out / "history" / attempt_id
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, d / n.replace("/", "__"))
            saved.append(n)
    return saved


# ---------------------------------------------------------------------------------------------------- statistics --
def statistics(states: list, evidence: list, job_classes: Counter) -> dict:
    """Completion, scientific success, parity and resource failures, reported separately (never one 'pass' rate)."""
    st = Counter(s["state"] for s in states)
    outcomes = Counter(a["outcome"] for s in states for a in s["arms"].values())
    att = [x for s in states for v in s["attempts"].values() for x in v]
    interrupted = [x for x in att if x.get("failure_class") in INTERRUPTED_CLASSES or x.get("outcome") == "INTERRUPTED"]
    secs = [a.get("seconds") or 0.0 for s in states for a in s["arms"].values()]
    t_secs = [a.get("seconds") or 0.0 for s in states for a in s["arms"].values() if a["outcome"] == "ARM_TIMEOUT"]
    v2 = Counter(("OK" if v == "OK" else str(v).split(":")[0]) for e in evidence for v in e["v2_arm_status"].values())
    succ = [c for e in evidence for c in e["success_set_changes"]]
    direction = Counter(("V2_OK->V3_BLOCKED" if c["v2_status"] == "OK" else
                         "V2_BLOCKED->V3_OK" if c["v3_status"] == "OK" else "BLOCKED_CLASS_CHANGED") for c in succ)
    fields = sum(e["fields_compared"] for e in evidence)
    diffs = sum(e["field_differences"] for e in evidence)
    mism = sum(len(e["mismatches"]) for e in evidence)
    return {
        "completion": {"budgets_total": len(states), "budgets_complete": st.get("COMPLETE", 0),
                       "budgets_partial": st.get("PARTIAL", 0), "budgets_not_started": st.get("NOT_STARTED", 0),
                       "arms_expected": sum(s["arms_expected"] for s in states),
                       "arm_checkpoints": sum(s["arms_recorded"] for s in states),
                       "arm_attempts": len(att), "interrupted_arm_attempts": len(interrupted),
                       "completed_arm_wall_seconds": round(sum(secs), 3),
                       "completed_arm_wall_hours": round(sum(secs) / 3600, 3)},
        "scientific_success": {"v3_arms_by_outcome": dict(outcomes), "v3_arms_ok": outcomes.get("OK", 0),
                               "v3_design_cap_skips": outcomes.get("SCIENTIFIC_CAP", 0),
                               "v2_arms_by_status_in_compared_budgets": dict(v2),
                               "arms_ok_in_both": sum(e["compare"].get("arms_ok_both", 0) for e in evidence)},
        "parity": {"budgets_compared": len(evidence), "fields_compared": fields, "field_differences": diffs,
                   "mismatch_rows": mism,
                   "status": ("NO_COMPARABLE_BUDGET" if not evidence else
                              "IDENTICAL_ON_COMMON_SUCCESS_SET" if diffs == 0 and mism == 0 else "DIFFERENT")},
        "resource_failures": {"v3_arm_timeouts": outcomes.get("ARM_TIMEOUT", 0),
                              "v3_arm_timeout_wall_hours": round(sum(t_secs) / 3600, 3),
                              "v3_memory_errors": outcomes.get("MEMORY_ERROR", 0),
                              "v3_resource_blocked_after_retry": sum(v for k, v in outcomes.items()
                                                                     if k in ("OOM_KILLED", "MEMORY_GUARD_KILLED",
                                                                              "JOB_TIMEOUT", "KILLED_UNATTRIBUTED")),
                              "success_set_changes": len(succ), "success_set_change_direction": dict(direction),
                              "job_attempt_failure_classes": dict(job_classes)}}
