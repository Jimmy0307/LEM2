"""DEFECT-V31-01 reproducer (not fixed on this branch; fix proposal in docs/research/phase3_v31/DEFECT_V31_01_*.md).

phase3/loader.py load_cached builds the cache path with Path.with_suffix, which treats everything after the last
'.' of the dataset stem as a suffix. For PMLB:GAMETES_Epistasis_2_Way_20atts_0.1H_EDM_1_1 (DATASET50) it looks for
PMLB__GAMETES_Epistasis_2_Way_20atts_0.json, although phase3.fetch wrote <stem>.json, so the COMPUTE stage fails
closed with LOAD_FAILED (PROGRAM_ERROR) and the dataset can never be computed. The xfail is strict: once the loader is
fixed this test passes and pytest reports XPASS as a failure, forcing this file to be updated with the fix.
"""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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
@pytest.mark.xfail(strict=True, raises=FileNotFoundError, reason="DEFECT-V31-01: with_suffix truncates dotted stems")
def test_dotted_dataset_loads_from_a_verified_fetch_cache():
    full = load_cached(DS, str(CACHE))
    assert full.dataset == DS
