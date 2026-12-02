"""GPU backend parity tests (2026-12-02). Skipped unless CuPy and a CUDA device are available (GPU venv only)."""
from __future__ import annotations

import numpy as np
import pytest

cp = pytest.importorskip("cupy")
try:
    cp.cuda.runtime.getDeviceCount()
except Exception:  # noqa: BLE001 - no driver / no device
    pytest.skip("no CUDA device", allow_module_level=True)

from engines import primitive_parity as PP  # noqa: E402
from engines.parity import run as golden_parity  # noqa: E402
from engines.primitives import get_backend  # noqa: E402

GPU = ("gpu_dense", "gpu_bitset")


@pytest.mark.parametrize("backend", GPU)
def test_gpu_primitives_match_naive_definitions(backend):
    rows = PP.run([backend], cases=200)
    bad = [r for r in rows if not r["PASS"]]
    assert not bad, bad


@pytest.mark.parametrize("backend", GPU)
@pytest.mark.parametrize("lane", ["lem2", "prism", "ripper_style", "drsa_domlem"])
def test_gpu_golden_and_trace_parity(backend, lane):
    rows = golden_parity([backend], [1, 7, 1024], [lane])
    assert rows and all(r["PASS"] for r in rows), [(r["fixture"], r["first_divergence"]) for r in rows if not r["PASS"]]


def test_gpu_bitset_layout_equals_cpu_bitset():
    g, c = get_backend("gpu_bitset"), get_backend("cpu_bitset")
    rng = np.random.default_rng(5)
    for n in (1, 63, 64, 65, 130, 1000):
        m = rng.random(n) < 0.4
        assert np.array_equal(g.to_host(g.from_bool(m)), c.from_bool(m))
        assert g.popcount(g.full(n)) == n           # padding bits stay zero


def test_gpu_workspace_cap_raises_out_of_memory():
    be = get_backend("gpu_dense", workspace_bytes=32 * 1024 ** 2)
    try:
        with pytest.raises(cp.cuda.memory.OutOfMemoryError):
            cp.zeros(64 * 1024 ** 2, dtype=cp.uint8)
    finally:
        be.pool.set_limit(size=2 * 1024 ** 3)
        be.pool.free_all_blocks()


def test_gpu_empty_concept_lower_approximation():
    be = get_backend("gpu_dense")
    codes = np.array([[0], [1], [1]])
    out = be.to_host(be.class_lower_mask(codes, be.from_bool(np.zeros(3, dtype=bool))))
    assert not out.any()
