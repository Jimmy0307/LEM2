"""Spark backend tests (run inside the Spark container; skipped where pyspark is not importable).

  docker/spark/run_spark.sh <out> 900 tests python -m pytest -p no:cacheprovider -q tests/test_spark_backend.py

Per-test timeout: 120 s (SIGALRM; the test fails with TimeoutError).  Fixtures only.
"""
from __future__ import annotations

import json
import signal
import time

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pyspark")

from engines import trace as T  # noqa: E402
from engines.parity import ITEMS_DRSA, ITEMS_EQ  # noqa: E402
from engines.primitives import get_backend  # noqa: E402
from engines.reference_traces import CACHE, GOLD, load  # noqa: E402
from engines.spark import governance as G  # noqa: E402
from engines.spark.backend import SparkBackend  # noqa: E402
from engines.spark.checkpoint import Store, publish, read_valid  # noqa: E402
from engines.spark.guard import CollectBudgetExceeded, CollectGuard  # noqa: E402
from engines.spark.session import MASTER, build_session  # noqa: E402

PER_TEST_TIMEOUT_S = G.TEST_TIMEOUT_S
EXCLUDED = ("OML51:openml_1169", "OML51:openml_42732")


@pytest.fixture(autouse=True)
def _per_test_timeout():
    def _alarm(signum, frame):
        raise TimeoutError(f"test exceeded {PER_TEST_TIMEOUT_S} s")
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(PER_TEST_TIMEOUT_S)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, old)


@pytest.fixture(scope="module")
def spark():
    s = build_session()
    yield s
    s.stop()


def _gsha(rel):
    return json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]


# ------------------------------------------------------------------ governance: refusals happen before Spark
def test_session_is_exactly_local2(spark):
    assert spark.sparkContext.master == MASTER == "local[2]"
    assert spark.conf.get("spark.sql.shuffle.partitions") == "4"
    assert spark.sparkContext.getConf().get("spark.driver.maxResultSize") == "256m"


def test_other_master_is_refused():
    with pytest.raises(ValueError, match="local\\[2\\]"):
        build_session({"spark.master": "local[4]"})


def test_more_than_5000_rows_refused_before_any_job(spark):
    with pytest.raises(G.SparkRefused, match="RESOURCE_GATE"):
        G.admit_rows(5001, "unit")
    G.admit_rows(5000, "unit")                                     # the limit itself is allowed
    sbe = SparkBackend(spark, greedy_on_spark=True)
    codes = np.zeros((5001, 2), dtype=np.int32)
    y = np.zeros(5001, dtype=np.int32)
    for call in (lambda: sbe.positive_region_size(codes, y),
                 lambda: sbe.class_lower_mask(codes, y == 0),
                 lambda: sbe.support_counts(codes, [[(0, 0)]], y, [0]),
                 lambda: sbe.popcount_and_many(np.ones((2, 5001), dtype=bool), y == 0),
                 lambda: sbe.threshold_counts(np.zeros(5001), [0.0], ">=", y == 0, y == 0),
                 lambda: sbe.dominance_extrema(np.zeros((5001, 1)), y, 64),
                 lambda: sbe.dominance_layer(np.zeros((5001, 1)), y == 0, "upward", 64)):
        with pytest.raises(G.SparkRefused):
            call()
    assert sbe.jobs == {}                                          # nothing reached Spark


@pytest.mark.parametrize("ds", EXCLUDED)
def test_excluded_datasets_never_run_on_spark(ds):
    with pytest.raises(G.SparkRefused, match="never runs on Spark local mode"):
        G.admit(ds)
    with pytest.raises(G.SparkRefused):
        G.admit(ds, 10)                                            # refused regardless of size
    from engines.spark import e4_reference as E4
    with pytest.raises(G.SparkRefused):
        E4.admit_all([{"dataset": ds}])
    from harness.components import DatasetExcluded, DatasetRegistry
    with pytest.raises(DatasetExcluded):
        DatasetRegistry(csv_cache=CACHE).load(ds)


def test_fixture_datasets_are_admitted():
    from reference_baseline import golden
    for ds in golden.FIXTURE_DATASETS:
        G.admit(ds, 345)


# ------------------------------------------------------------------ bounded collects
def test_collect_budget_fails_closed(spark):
    sbe = SparkBackend(spark, guard=CollectGuard(budget_bytes=1024))
    codes = np.arange(300, dtype=np.int32).reshape(-1, 1)          # 300 pure groups -> > 1 KiB of keys
    with pytest.raises(CollectBudgetExceeded):
        sbe.class_lower_mask(codes, np.ones(300, dtype=bool))
    g = CollectGuard()
    with pytest.raises(CollectBudgetExceeded, match="more than 3 result rows"):
        g.collect_rdd("unit", spark.sparkContext.parallelize(range(10), 2), 3, 8)
    with pytest.raises(CollectBudgetExceeded, match="row bound"):
        CollectGuard(row_bound=5).plan("unit", 6, 10)


# ------------------------------------------------------------------ failure policy
def test_timeout_cancels_jobs_and_is_not_retried(spark):
    ev = []

    def slow():
        return spark.sparkContext.parallelize([1, 2], 2).map(lambda x: time.sleep(30) or x).collect()
    status, rec = G.run_task(slow, "unit-timeout", spark, timeout_s=2, evidence=ev)
    assert status == "TIMEOUT" and len(ev) == 1
    assert spark.sparkContext.parallelize([1, 2, 3], 2).sum() == 6   # session still usable afterwards


def test_infra_fault_retried_at_most_once_parity_never():
    ev = []

    def infra():
        raise RuntimeError("Py4JNetworkError: Answer from Java side is empty")
    assert G.run_task(infra, "unit-infra", evidence=ev)[0] == "INFRA" and len(ev) == 2
    ev = []

    def parity():
        raise G.ParityFailure("sha differs")
    assert G.run_task(parity, "unit-parity", evidence=ev)[0] == "PARITY_FAIL" and len(ev) == 1


# ------------------------------------------------------------------ checkpoints
def test_checkpoint_publish_never_overwrites(tmp_path):
    p = tmp_path / "t" / "a.json"
    assert publish(p, {"task_hash": "a", "v": 1})
    assert not publish(p, {"task_hash": "a", "v": 2})
    assert read_valid(p)["v"] == 1
    s1 = Store(tmp_path / "root", "c1", {"x": 1})
    s2 = Store(tmp_path / "root", "c1", {"x": 1})
    assert s1.dir == s2.dir
    meta = json.loads((s1.dir / "META.json").read_text())
    (tmp_path / "other").mkdir()
    s3 = Store(tmp_path / "other", "c1", {"x": 1})
    (s3.dir / "META.json").unlink()
    (s3.dir / "META.json").write_text(json.dumps({**meta, "format": "old-format"}))
    s4 = Store(tmp_path / "other", "c1", {"x": 1})
    assert s4.dir != s3.dir and s4.dir.name.endswith("__v2")      # version mismatch -> new directory
    with pytest.raises(ValueError, match="known code commit"):
        Store(tmp_path / "x", "UNKNOWN", {})


def test_invalid_checkpoint_is_quarantined_not_overwritten(tmp_path):
    p = tmp_path / "store" / "tasks" / "h.json"
    p.parent.mkdir(parents=True)
    p.write_text('{"task_hash": "h", "v": 0, "content_sha256": "bad"}')
    assert read_valid(p) is None
    assert publish(p, {"task_hash": "h", "v": 1})
    assert read_valid(p)["v"] == 1
    q = list((tmp_path / "store" / "quarantine").iterdir())
    assert len(q) == 1 and '"bad"' in q[0].read_text()            # the invalid file is kept as evidence
    p2 = tmp_path / "store" / "tasks" / "k.json"
    p2.write_text("[1, 2]")                                        # non-dict JSON -> invalid, not a crash
    assert read_valid(p2) is None


def test_e4_deliberate_stop_and_resume(spark, tmp_path):
    from engines.spark import e4_reference as E4
    lanes = ("drsa_domlem",)
    rows1, s1 = E4.run(spark, tmp_path / "ck", "testcommit", stop_after=3, lanes=lanes)
    assert s1["executed_now"] == 3 and s1["completed_after"] == 3
    rows2, s2 = E4.run(spark, tmp_path / "ck", "testcommit", lanes=lanes)
    assert s2["completed_before"] == 3 and s2["executed_now"] == 1 and s2["completed_after"] == 4
    assert all(r["PASS"] for r in rows2)
    assert sum(r["from_checkpoint"] for r in rows2) == 3
    rows3, s3 = E4.run(spark, tmp_path / "fresh", "testcommit", lanes=lanes)
    assert s3["final"] == s2["final"]                                # resumed == uninterrupted


# ------------------------------------------------------------------ parity
def test_primitives_small_sample(spark):
    from engines.spark import primitive_parity as SP
    rows, _ = SP.run(spark, cases_naive=6, cases_direct=6)
    assert rows and all(r["PASS"] for r in rows), [r for r in rows if not r["PASS"]]


@pytest.mark.parametrize("partitions", [1, 2, 7])
@pytest.mark.parametrize("block", [1, 16, 64])
def test_dominance_partition_block_and_order_invariance(spark, partitions, block):
    rng = np.random.default_rng([partitions, block])
    X = np.round(rng.uniform(0, 3, size=(70, 3)), 0)
    rank = rng.integers(1, 4, size=70).astype(np.int32)
    cpu = get_backend("cpu_dense")
    exp = cpu.dominance_extrema(X, rank, block)
    for rps, tps in ((None, None), (5, 9)):
        got = SparkBackend(spark, partitions=partitions, row_perm_seed=rps, task_perm_seed=tps).dominance_extrema(
            X, rank, block)
        assert np.array_equal(got[0], exp[0]) and np.array_equal(got[1], exp[1])


def test_lem2_iris_centralized_full_spark_induction(spark):
    from harness.components import DatasetRegistry
    rel = "lem2/UCI20__iris__seed01__CENTRALIZED.json"
    ref = load(rel)["trace"]
    data = DatasetRegistry(csv_cache=CACHE).load("UCI20:iris")
    sbe = SparkBackend(spark, greedy_on_spark=True)
    t, p = T.equality_run(data, "lem2", "CENTRALIZED", sbe, "engine")
    assert T.sha(p) == _gsha(rel)
    cmp_ = T.compare_traces(ref, t)
    assert all(cmp_.get(k, True) for k in ITEMS_EQ), T.first_divergence(ref, t)
    assert sbe.jobs.get("popcount_and_many", 0) > 0 and sbe.jobs.get("positive_region_size", 0) > 0


def test_spark_support_counts_equal_trace(spark):
    from harness.components import DatasetRegistry
    from engines.spark.equality import pooled_training, spark_support_counts
    ref = load("prism/PMLB__bupa__seed01__FED_IID.json")["trace"]
    data = DatasetRegistry(csv_cache=CACHE).load("PMLB:bupa")
    pooled, _, _ = pooled_training(data, "FED_IID")
    got = spark_support_counts(SparkBackend(spark, partitions=7), T._replay_rules(ref["union_rules_in_order"]),
                               pooled, data.target)
    assert got == ref["support_counts"]


@pytest.mark.parametrize("mode", ["strict", "fused"])
def test_drsa_greco_full_trace_on_spark(spark, mode):
    rel = "drsa_domlem/GRECO2001_TABLE1.json"
    ref = load(rel)["trace"]
    t, p = T.drsa_run("GRECO2001_TABLE1", SparkBackend(spark), mode, 16)
    assert T.sha(p) == _gsha(rel)
    cmp_ = T.compare_traces(ref, t)
    assert all(cmp_.get(k, True) for k in ITEMS_DRSA), T.first_divergence(ref, t)


def test_reflexivity_still_asserted_on_spark(spark):
    with pytest.raises(AssertionError, match="reflexivity"):
        SparkBackend(spark).dominance_extrema(np.array([[np.nan], [1.0]]), np.array([1, 2], dtype=np.int32), 2)


def test_partitions_never_learn_rules():
    """Structural guard: the Spark backend exposes counting primitives only; no induction entry point."""
    import inspect
    from engines.spark import backend as B
    src = inspect.getsource(B)
    for banned in ("induce_lem2(", "find_rules(", "union_rules(", "Rule("):
        assert banned not in src
    assert isinstance(pd.__version__, str)
