"""DEFECT-V31-01: dataset names containing a '.' could not be loaded from the verified fetch cache.

phase3/loader.py load_cached built the cache path with Path.with_suffix, which treats everything after the last '.'
of the dataset stem as a suffix (PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1 looked for
PMLB__GAMETES_Epistasis_2_Way_20atts_0.json), so the COMPUTE stage failed closed with LOAD_FAILED. Fixed (decision D2,
option A) in its own commit; the pre-fix commit is audit_state.DEFECT_V31_01_PRE_FIX_COMMIT. These tests keep the
reproducer (the dotted dataset now loads) and verify the declared compute equivalence the fix relies on.
"""
from __future__ import annotations

import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from phase3 import audit_state as S  # noqa: E402
from phase3.loader import load_cached  # noqa: E402

DS = "PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1"
CACHE = Path(os.environ.get("LEM2_V31_PROBE_CACHE", "/home/user/lem2_backend_runs/v31/cost_probe/cache"))


def test_affected_names_in_frozen_lists():
    """Pure path check, no data needed: which frozen dataset names hit the with_suffix collision."""
    hit = []
    for f in ("DATASET50_MANIFEST.csv", "DATASET50_RESERVE.csv"):
        p = ROOT / "docs/research/phase3_20261203" / f
        for r in csv.DictReader(open(p, encoding="utf-8")):
            s = Path("prepared") / r["dataset"].replace(":", "__", 1)
            if s.with_suffix(".json").name != s.name + ".json":
                hit.append((f, r["dataset"]))
    assert [d for f, d in hit if f.startswith("DATASET50_MANIFEST")] == [DS]
    assert len(hit) == 6


@pytest.mark.skipif(not (CACHE / "prepared" / (DS.replace(":", "__", 1) + ".json")).exists(),
                    reason="verified fetch cache for the GAMETES dataset not available")
def test_dotted_dataset_loads_from_a_verified_fetch_cache():
    full = load_cached(DS, str(CACHE))
    assert full.dataset == DS


def _git(*args):
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, timeout=60)
    except FileNotFoundError:                       # no git binary: skip with a reason instead of a collection error
        return subprocess.CompletedProcess(["git", *args], 127, b"", b"git not installed")


def test_path_is_unchanged_for_every_undotted_frozen_name():
    """The equivalence argument: for every name without a '.', the fixed lookup equals the pre-fix one."""
    n = 0
    for f in ("DATASET50_MANIFEST.csv", "DATASET50_RESERVE.csv"):
        for r in csv.DictReader(open(ROOT / "docs/research/phase3_20261203" / f, encoding="utf-8")):
            s = Path("prepared") / r["dataset"].replace(":", "__", 1)
            for ext in (".json", ".pkl"):
                if "." not in s.name:
                    assert s.with_name(s.name + ext) == s.with_suffix(ext)
                    n += 1
    assert n >= 2 * 70


@pytest.mark.skipif(_git("cat-file", "-e", S.DEFECT_V31_01_PRE_FIX_COMMIT).returncode != 0,
                    reason="no git binary, or the pre-fix commit is not in this clone")
def test_declared_equivalence_is_exactly_the_loader_path_change():
    """The pre-fix commit and this tree differ, among the compute sources, only in the declared two loader lines."""
    pre = S.DEFECT_V31_01_PRE_FIX_COMMIT
    eq = S.DECLARED_EQUIVALENCES[S.V3_COMPUTE_FINGERPRINT]
    assert eq["pre_fix_commit"] == pre and eq["equivalent_to"] == S.compute_fingerprint(ROOT)
    allf = _git("ls-tree", "-r", "--name-only", pre).stdout.decode().split()
    names = sorted({p.relative_to(ROOT).as_posix() for g in S.COMPUTE_GLOBS for p in ROOT.glob(g)
                    if "__pycache__" not in p.parts})
    assert names == sorted(n for n in allf if n in set(names))          # same compute file set
    old = {n: _git("show", f"{pre}:{n}").stdout for n in names}
    assert S.compute_fingerprint(ROOT, lambda n: old[n], names) == S.V3_COMPUTE_FINGERPRINT
    changed = [n for n in names if old[n] != (ROOT / n).read_bytes()]
    assert changed == list(eq["files"]) == ["phase3/loader.py"]
    cur = (ROOT / "phase3/loader.py").read_text()
    fixed = ('    rec = json.loads(stem.with_name(stem.name + ".json").read_text())   # DEFECT-V31-01: dotted names\n'
             '    blob = stem.with_name(stem.name + ".pkl").read_bytes()\n')
    prefix = ('    rec = json.loads(stem.with_suffix(".json").read_text())\n'
              '    blob = stem.with_suffix(".pkl").read_bytes()\n')
    assert cur.count(fixed) == 1 and cur.replace(fixed, prefix).encode() == old["phase3/loader.py"]
