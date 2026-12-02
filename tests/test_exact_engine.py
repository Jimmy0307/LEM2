"""Exact-engine parity tests (2026-12-02): CPU backends vs the CPU reference baseline, fixtures only."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from engines import primitive_parity as PP
from engines import trace as T
from engines.parity import run as golden_parity
from engines.primitives import get_backend
from engines.reference_traces import CACHE, load

CPU = ("cpu_dense", "cpu_bitset")


@pytest.mark.parametrize("backend", CPU)
def test_primitives_match_naive_definitions(backend):
    rows = PP.run([backend], cases=200)
    bad = [r for r in rows if not r["PASS"]]
    assert not bad, bad


@pytest.mark.parametrize("backend", CPU)
@pytest.mark.parametrize("lane", ["lem2", "prism", "ripper_style", "drsa_domlem"])
def test_golden_and_trace_parity(backend, lane):
    rows = golden_parity([backend], [1, 7, 1024], [lane])
    assert rows and all(r["PASS"] for r in rows), [(r["fixture"], r["first_divergence"]) for r in rows if not r["PASS"]]


def test_bitset_padding_bits_stay_zero():
    be = get_backend("cpu_bitset")
    for n in (1, 63, 64, 65, 130):
        a = be.from_bool(np.ones(n, dtype=bool))
        b = be.andnot(be.full(n), be.empty(n))
        for s in (a, b, be.or_(a, b), be.and_(a, b)):
            assert be.popcount(s) == n


def test_dominance_reflexivity_is_asserted():
    be = get_backend("cpu_dense")
    X = np.array([[np.nan], [1.0]])           # NaN breaks reflexivity (x >= x is False) -> must fail closed
    with pytest.raises(AssertionError, match="reflexivity"):
        be.dominance_extrema(X, np.array([1, 2], dtype=np.int32), 2)


# ------------------------------------------------------------------ negative tests: divergences must be detected
def test_swapped_rule_order_is_detected():
    from harness.components import DatasetRegistry
    ref = load("ripper_style/UCI20__iris__seed01__CENTRALIZED.json")["trace"]
    bad = copy.deepcopy(ref)
    rules = bad["client_rules_in_order"]["central"]
    assert len(rules) >= 2
    rules[0], rules[1] = rules[1], rules[0]
    data = DatasetRegistry(csv_cache=CACHE).load("UCI20:iris")
    t, _ = T.equality_run(data, "ripper_style", "CENTRALIZED", get_backend("cpu_bitset"), "replay", bad)
    cmp_ = T.compare_traces(ref, t)
    assert not cmp_["client_rules_in_order"]


def test_changed_support_count_is_detected():
    ref = load("lem2/UCI20__iris__seed01__CENTRALIZED.json")["trace"]
    bad = copy.deepcopy(ref)
    bad["support_counts"][0] += 1
    assert not T.compare_traces(ref, bad)["support_counts"]
    assert T.first_divergence(ref, bad).startswith("$.support_counts[0]")


def test_drsa_engine_refuses_undefined_semantics():
    from engines import drsa_engine as D
    from reference_baseline.drsa import adapter as A
    frame, spec = A.greco_table_1_spec()
    bad = A.DrsaSpec((("q1", "up"),), spec.decision, spec.class_order, spec.source)
    with pytest.raises(A.DefinitionRequired):
        D.DrsaProblem(frame, bad, get_backend("cpu_dense"))


def test_prism_and_ripper_induction_not_claimed_on_backend():
    from harness.components import DatasetRegistry
    data = DatasetRegistry(csv_cache=CACHE).load("UCI20:iris")
    with pytest.raises(NotImplementedError):
        T.equality_run(data, "prism", "CENTRALIZED", get_backend("cpu_dense"), "engine")
