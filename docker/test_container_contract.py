"""Offline checks that the image contains a runnable, correctly pinned LEM2 code base (v2, 2026-12-02)."""
import importlib
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("experiments.expanded_42seeds_20261120.run", "experiments.protocol_compare_20261128.run",
           "experiments.protocol_602020_20261130.run")
EXCLUDED = {"OML51:openml_1169", "OML51:openml_42732"}


@pytest.mark.parametrize("module", MODULES)
def test_registered_scope_is_188_in_every_experiment(module):
    run = importlib.import_module(module)
    _, chosen = run.selected_registry()
    assert len(chosen) == 188
    assert EXCLUDED <= set(chosen.dataset)          # still registered (transparency) ...


def test_exclusion_registry_scope_and_ids():
    reg = json.loads((ROOT / "docker" / "DATASET_EXCLUSION_REGISTRY.json").read_text(encoding="utf-8"))
    assert reg["scope"] == {"registered_datasets": 188, "eligible_datasets": 186, "excluded_datasets": 2}
    assert {e["dataset"] for e in reg["excluded"]} == EXCLUDED
    assert not any(reg["policy"][k] for k in ("auto_schedule", "retry_after_timeout", "count_as_missing_jobs"))


def test_scheduler_loads_and_enforces_exclusions():
    import sys
    sys.path.insert(0, str(ROOT / "docker"))
    import orchestrate
    assert orchestrate.load_exclusions() == EXCLUDED     # ... but never eligible
    src = (ROOT / "docker" / "orchestrate.py").read_text(encoding="utf-8")
    body = src[src.index("def main_loop"):]
    assert body.index("registry = [r for r in registry if r['dataset'] not in excluded]") < body.index("jobs = plan(")


@pytest.mark.parametrize("args", [["run", "protocol", "OML51:openml_1169", "1"],
                                  ["run", "p602020", "OML51:openml_42732", "1"],
                                  ["run-all", "expanded", "--datasets", "UCI20:iris,OML51:openml_1169"]])
def test_cli_refuses_excluded_datasets(args, tmp_path):
    env = {**os.environ, "LEM2_REPO_DIR": str(ROOT), "LEM2_WORK": str(tmp_path), "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(ROOT / "docker" / "lem2"), *args], env=env, capture_output=True, text=True)
    assert r.returncode == 3 and "EXCLUDED_RESOURCE_LIMIT" in r.stderr
    assert not (tmp_path / args[1]).exists()               # nothing was started


def test_cli_lists_three_experiments_and_scope(tmp_path):
    env = {**os.environ, "LEM2_REPO_DIR": str(ROOT), "LEM2_WORK": str(tmp_path), "HOME": str(tmp_path)}
    out = subprocess.run(["bash", str(ROOT / "docker" / "lem2"), "help"], env=env, capture_output=True, text=True).stdout
    for word in ("expanded", "protocol", "p602020", "80(60/20)/20", "OML51:openml_1169"):
        assert word in out


def test_pinned_runtime_versions():
    import numpy
    import pandas
    assert numpy.__version__ == "2.3.5" and pandas.__version__ == "2.2.3"


def test_git_revision_available_for_run_contract():
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert len(rev) == 40


@pytest.mark.parametrize("exp", ["expanded", "protocol", "p602020"])
def test_reference_results_are_bundled(exp):
    files = list((ROOT / "docker" / "reference" / exp).glob("*/seed01__*.json"))
    assert len(files) == 4, exp
    for f in files:
        assert json.loads(f.read_text())["rows"]
