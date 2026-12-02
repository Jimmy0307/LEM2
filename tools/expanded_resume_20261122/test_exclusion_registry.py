"""2026-12-02: permanent dataset exclusions are enforced by the scheduler.

Run (WSL): cd /tmp && /home/user/lem2_venv/bin/python -m pytest -q /mnt/d/Desk/LEM2_expanded_resume/tools/test_exclusion_registry.py
"""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import orchestrate  # noqa: E402

EXCLUDED = {"OML51:openml_1169", "OML51:openml_42732"}


def test_registry_scope_and_ids():
    reg = json.loads((HERE / "DATASET_EXCLUSION_REGISTRY.json").read_text(encoding="utf-8"))
    assert reg["scope"] == {"registered_datasets": 188, "eligible_datasets": 186, "excluded_datasets": 2}
    assert orchestrate.load_exclusions() == EXCLUDED
    assert not any(reg["policy"][k] for k in ("auto_schedule", "retry_after_timeout", "retry_with_other_protocol",
                                             "retry_with_other_algorithm", "count_as_missing_jobs",
                                             "expand_resources_to_reach_188"))


def test_registry_count_mismatch_is_an_error(tmp_path):
    reg = json.loads((HERE / "DATASET_EXCLUSION_REGISTRY.json").read_text(encoding="utf-8"))
    reg["scope"]["excluded_datasets"] = 3
    p = tmp_path / "r.json"
    p.write_text(json.dumps(reg), encoding="utf-8")
    with pytest.raises(ValueError):
        orchestrate.load_exclusions(p)


def test_missing_registry_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        orchestrate.load_exclusions(tmp_path / "absent.json")


def test_scheduler_filters_and_refuses_excluded():
    src = (HERE / "orchestrate.py").read_text(encoding="utf-8")
    body = src[src.index("def main_loop"):]
    assert "load_exclusions()" in body and "refusing excluded datasets" in body
    assert body.index("registry = [r for r in registry if r['dataset'] not in excluded]") < body.index("jobs = plan(")


def test_eligible_lists_never_contain_excluded():
    lst = Path("/home/user/lem2_runs/protocol_compare_20261128/DATASETS.txt")
    if not lst.exists():
        pytest.skip("run list not present")
    ids = set(lst.read_text().strip().split(","))
    assert len(ids) == 186 and not (ids & EXCLUDED)
