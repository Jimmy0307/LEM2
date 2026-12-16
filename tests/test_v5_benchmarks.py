import pandas as pd
import pytest

from phase3.v5_benchmark_lem2 import benchmark as lem2_benchmark
from phase3.v5_benchmark_reduct import benchmark as reduct_benchmark
from phase3.v5_benchmark_persistent import benchmark as persistent_benchmark


def test_small_benchmarks_check_rules_and_complete_candidate_set():
    frame = pd.DataFrame({"a": [0, 0, 1, 1], "b": [0, 0, 1, 1], "y": [0, 0, 1, 1]})
    r = reduct_benchmark(frame, ["a", "b"], "y")
    assert r["parity"] and r["results"]["v4_wide"]["result"]["candidate_count"] == 2
    assert lem2_benchmark(frame, ["a", "b"], "y", repeats=1)["rule_sequence_parity"]


def test_benchmark_refuses_large_scope():
    with pytest.raises(ValueError):
        reduct_benchmark(pd.DataFrame(index=range(1001)), [], "y")


def test_parquet_preflight_rejects_rows_before_loading(tmp_path, monkeypatch):
    pytest.importorskip("pyarrow")
    from phase3.v5_io import read_local_parquet
    path = tmp_path / "oversize.parquet"
    pd.DataFrame({"a": range(11)}).to_parquet(path)
    def must_not_load(*args, **kwargs):
        raise AssertionError("oversize table should not be loaded")
    monkeypatch.setattr(pd, "read_parquet", must_not_load)
    with pytest.raises(ValueError, match="row guard"):
        read_local_parquet(path, ["a"], max_rows=10)


def test_persistent_pair_compares_complete_solutions(tmp_path):
    frame = pd.DataFrame({"a": [0, 1], "b": [0, 1], "y": [0, 1]})
    report = persistent_benchmark(frame, ["a", "b"], "y", tmp_path / "paired")
    assert report["candidate_set_equal"]
    assert report["results"]["lazy"]["candidate_count"] == 2
