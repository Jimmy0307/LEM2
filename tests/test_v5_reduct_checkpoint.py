import json
import base64
import subprocess
import sys

import pandas as pd
import pytest
import numpy as np

from phase3.v5_reduct_checkpoint import compute_checkpoint
from roughset.reduct import select_minimum_reduct

CONTEXT = {"dataset_fingerprint": "fixture", "training_scope": "central", "row_identity": "ordered-fixture",
           "discretization": "already-discrete", "scientific_parameters": {"mode": "exact"}}


def test_checkpoint_all_minima_and_no_overwrite(tmp_path):
    df = pd.DataFrame({"b": [0, 0, 1, 1], "a": [0, 0, 1, 1], "y": [0, 0, 1, 1]})
    path = tmp_path / "red.json"
    result = compute_checkpoint(df, ["b", "a"], "y", path, CONTEXT)
    assert result == select_minimum_reduct(df, ["b", "a"], "y")
    rec = json.loads(path.read_text(encoding="utf-8"))
    assert rec["result"]["candidate_reducts"] == [["a"], ["b"]]
    assert rec["full_positive_region_size"] == 4
    assert list(np.unpackbits(np.frombuffer(base64.b64decode(rec["full_positive_region"]["data"]), dtype=np.uint8),
                              bitorder="little")[:4]) == [1, 1, 1, 1]
    assert rec["enumeration_complete"] is True
    with pytest.raises(FileExistsError):
        compute_checkpoint(df, ["b", "a"], "y", path, CONTEXT)
    assert compute_checkpoint(df, ["b", "a"], "y", path, CONTEXT, resume=True) == result
    changed = dict(CONTEXT, training_scope="different-client")
    with pytest.raises(ValueError, match="resume refused"):
        compute_checkpoint(df, ["b", "a"], "y", path, changed, resume=True)
    rec["result"]["candidate_count"] = 100
    path.write_text(json.dumps(rec), encoding="utf-8")
    with pytest.raises(ValueError, match="resume refused"):
        compute_checkpoint(df, ["b", "a"], "y", path, CONTEXT, resume=True)


def test_inconsistent_table_and_failure_is_not_checkpointed(tmp_path):
    df = pd.DataFrame({"a": [0, 0, 1], "b": [1, 1, 0], "y": [0, 1, 1]})
    path = tmp_path / "red.json"
    result = compute_checkpoint(df, ["a", "b"], "y", path, CONTEXT)
    assert result == select_minimum_reduct(df, ["a", "b"], "y")
    assert json.loads(path.read_text())["full_positive_region_size"] == 1
    rec = json.loads(path.read_text())
    assert list(np.unpackbits(np.frombuffer(base64.b64decode(rec["full_positive_region"]["data"]), dtype=np.uint8),
                              bitorder="little")[:3]) == [0, 0, 1]
    with pytest.raises(ValueError):
        compute_checkpoint(df, ["a"], "y", tmp_path / "bad.json", {})
    assert not (tmp_path / "bad.json").exists()


def test_randomized_checkpoint_matches_exhaustive_reference(tmp_path):
    rng = np.random.default_rng(391)
    for n in range(1, 31):
        matrix = rng.integers(0, 3, size=(8, 4))
        df = pd.DataFrame(matrix, columns=["z", "b", "a", "y"])
        features = ["z", "b", "a"]
        result = compute_checkpoint(df, features, "y", tmp_path / f"{n}.json", CONTEXT)
        assert result == select_minimum_reduct(df, features, "y")


@pytest.mark.parametrize("values", [[None, "a", None, "b"], pd.Categorical([None, "a", None, "b"])])
def test_missing_values_preserve_positive_region_membership(tmp_path, values):
    df = pd.DataFrame({"a": values, "y": ["0", "1", "0", "1"]})
    result = compute_checkpoint(df, ["a"], "y", tmp_path / "missing.json", CONTEXT)
    assert result == select_minimum_reduct(df, ["a"], "y")


def test_prepared_parquet_cli(tmp_path):
    pytest.importorskip("pyarrow")
    pd.DataFrame({"a": [0, 1], "y": [0, 1]}).to_parquet(tmp_path / "input.parquet")
    (tmp_path / "features.json").write_text('["a"]', encoding="utf-8")
    (tmp_path / "context.json").write_text(json.dumps(CONTEXT), encoding="utf-8")
    output = tmp_path / "result.json"
    completed = subprocess.run([sys.executable, "-m", "phase3.v5_reduct_checkpoint", "--table",
                                str(tmp_path / "input.parquet"), "--features-json", str(tmp_path / "features.json"),
                                "--target", "y", "--context", str(tmp_path / "context.json"),
                                "--out", str(output)], capture_output=True, text=True, check=True)
    assert json.loads(completed.stdout)["candidate_count"] == 1
    assert json.loads(output.read_text(encoding="utf-8"))["result"]["selected_reduct"] == ["a"]
