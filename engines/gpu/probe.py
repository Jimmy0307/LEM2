"""GPU environment probe (step 1 of the GPU plan): driver, compute capability, CUDA runtime, NVRTC, a compiled
kernel for the device architecture, the popcount intrinsic, and bit-exact round trips.

  python -m engines.gpu.probe --out GPU_ENVIRONMENT_MANIFEST.json
Never changes drivers or system state; read-only apart from the output file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from importlib import metadata


def _pkg(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _nvidia_smi():
    q = "name,driver_version,compute_cap,memory.total,memory.used,pstate"
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=30).stdout.strip()
        head = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=30).stdout.splitlines()[:4]
        return {"query": dict(zip(q.split(","), [s.strip() for s in out.split(",")])), "header": head}
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


def probe() -> dict:
    import cupy as cp
    import numpy as np
    rt = cp.cuda.runtime
    dev = cp.cuda.Device(0)
    props = rt.getDeviceProperties(0)
    cc = f"{props['major']}.{props['minor']}"
    res = {
        "host": {"python": platform.python_version(), "executable": sys.prefix, "platform": platform.platform()},
        "packages": {p: _pkg(p) for p in ("cupy-cuda12x", "nvidia-cuda-runtime-cu12", "nvidia-cuda-nvrtc-cu12",
                                          "fastrlock", "numpy", "pandas", "scipy", "pyarrow")},
        "nvidia_smi": _nvidia_smi(),
        "device": {"name": props["name"].decode() if isinstance(props["name"], bytes) else props["name"],
                   "compute_capability": cc, "total_global_mem_bytes": int(props["totalGlobalMem"]),
                   "multiprocessors": int(props["multiProcessorCount"])},
        "cuda": {"driver_version": rt.driverGetVersion(), "runtime_version": rt.runtimeGetVersion(),
                 "nvrtc_version": list(cp.cuda.nvrtc.getVersion()),
                 "cupy_cuda_path": cp.cuda.get_cuda_path()},
        "checks": {},
    }
    # compiled kernel for the device architecture (NVRTC must know sm_XY)
    k = cp.RawKernel(r"""
    extern "C" __global__ void pc(const unsigned long long* a, int* out, int n) {
        int i = blockDim.x * blockIdx.x + threadIdx.x;
        if (i < n) out[i] = __popcll(a[i]);
    }""", "pc")
    rng = np.random.default_rng(1)
    words = rng.integers(0, 2 ** 63 - 1, size=4097, dtype=np.int64).astype(np.uint64)
    words[:3] = np.array([0, np.iinfo(np.uint64).max, 1], dtype=np.uint64)
    d = cp.asarray(words)
    out = cp.zeros(words.size, dtype=cp.int32)
    k(((words.size + 255) // 256,), (256,), (d, out, np.int32(words.size)))
    dev.synchronize()
    res["checks"]["nvrtc_compile_and_launch"] = True
    res["checks"]["popcll_matches_numpy_bitwise_count"] = bool(np.array_equal(
        cp.asnumpy(out), np.bitwise_count(words).astype(np.int32)))
    res["checks"]["roundtrip_uint64_bit_exact"] = bool(np.array_equal(cp.asnumpy(d), words))
    x = rng.uniform(-3, 3, size=(257, 3))
    res["checks"]["roundtrip_float64_bit_exact"] = bool(np.array_equal(cp.asnumpy(cp.asarray(x)).view(np.uint64),
                                                                       x.view(np.uint64)))
    res["checks"]["float64_negation_exact"] = bool(np.array_equal(cp.asnumpy(-cp.asarray(x)), -x))
    res["checks"]["mempool_limit_enforced"] = _limit_check(cp)
    res["compute_capability_supported"] = cc in ("12.0",) and res["cuda"]["nvrtc_version"] >= [12, 8]
    res["probe_sha256"] = hashlib.sha256(json.dumps(res, sort_keys=True, default=str).encode()).hexdigest()
    return res


def _limit_check(cp) -> bool:
    pool = cp.get_default_memory_pool()
    old = pool.get_limit()
    pool.set_limit(size=64 * 1024 ** 2)
    try:
        cp.zeros(128 * 1024 ** 2, dtype=cp.uint8)
        ok = False
    except cp.cuda.memory.OutOfMemoryError:
        ok = True
    finally:
        pool.set_limit(size=old)
        pool.free_all_blocks()
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    res = probe()
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, default=str)
    print(json.dumps({"device": res["device"], "cuda": res["cuda"], "checks": res["checks"],
                      "compute_capability_supported": res["compute_capability_supported"]}, default=str))
    return 0 if all(res["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
