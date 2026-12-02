"""SparkSession factory: exactly local[2], fixed partitioning, explicit driver result budget."""
from __future__ import annotations

import os
import platform
import subprocess
from importlib import metadata

MASTER = "local[2]"                      # hard resource limit: 2 worker threads, no task retries (local mode)
SHUFFLE_PARTITIONS = 4                   # fixed spark.sql.shuffle.partitions
DEFAULT_PARALLELISM = 2
DRIVER_MAX_RESULT_SIZE = "256m"          # Spark-side cap; engines.spark.guard enforces the same budget before collect
DRIVER_MEMORY = "2g"                     # container --memory 4g

SPARK_CONF = {
    "spark.master": MASTER,
    "spark.app.name": "lem2-spark-exact",
    "spark.sql.shuffle.partitions": str(SHUFFLE_PARTITIONS),
    "spark.default.parallelism": str(DEFAULT_PARALLELISM),
    "spark.driver.maxResultSize": DRIVER_MAX_RESULT_SIZE,
    "spark.driver.memory": DRIVER_MEMORY,
    "spark.sql.adaptive.enabled": "false",            # no runtime re-partitioning: partition counts stay fixed
    "spark.sql.execution.arrow.pyspark.enabled": "false",
    "spark.sql.session.timeZone": "UTC",
    "spark.ui.enabled": "false",
    "spark.ui.showConsoleProgress": "false",
    "spark.python.worker.reuse": "true",
    "spark.task.maxFailures": "1",
    "spark.executorEnv.PYTHONHASHSEED": "0",
    "spark.driver.bindAddress": "127.0.0.1",
    "spark.driver.host": "127.0.0.1",
}


def build_session(extra: dict | None = None):
    """Fresh (or existing) SparkSession with SPARK_CONF.  Refuses any master other than local[2]."""
    from pyspark.sql import SparkSession
    conf = dict(SPARK_CONF, **(extra or {}))
    if conf["spark.master"] != MASTER:
        raise ValueError(f"Spark master must be exactly {MASTER} (got {conf['spark.master']!r})")
    if "spark.local.dir" not in conf and os.environ.get("SPARK_LOCAL_DIR"):
        conf["spark.local.dir"] = os.environ["SPARK_LOCAL_DIR"]
    b = SparkSession.builder
    for k, v in conf.items():
        b = b.config(k, v)
    spark = b.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    got = spark.sparkContext.master
    if got != MASTER:
        spark.stop()
        raise RuntimeError(f"SparkContext master is {got!r}, expected {MASTER}")
    eff = spark.sparkContext.getConf()
    bad = {k: (v, eff.get(k, None)) for k, v in conf.items() if eff.get(k, None) != v}
    if bad:   # e.g. getOrCreate returned an existing session that silently ignored the builder conf
        raise RuntimeError(f"effective Spark conf differs from the requested conf: {bad}")
    return spark


def effective_conf(spark) -> dict:
    sc = spark.sparkContext.getConf()
    return {k: sc.get(k, None) for k in sorted(SPARK_CONF)}


def versions(spark=None) -> dict:
    out = {"python": platform.python_version()}
    for p in ("pyspark", "py4j", "numpy", "pandas", "scipy", "pytest"):
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = None
    try:
        r = subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=30)
        out["java_version_banner"] = (r.stderr or r.stdout).strip().splitlines()
    except Exception as exc:  # noqa: BLE001 - recorded, not fatal
        out["java_version_banner"] = [f"UNAVAILABLE: {exc}"]
    if spark is not None:
        out["spark"] = spark.version
        jvm = spark.sparkContext._jvm
        out["jvm_java_version"] = jvm.java.lang.System.getProperty("java.version")
        out["jvm_java_vendor"] = jvm.java.lang.System.getProperty("java.vendor")
        out["scala_version"] = jvm.scala.util.Properties.versionNumberString()
    return out


def main(argv=None):
    """python -m engines.spark.session --out /out/versions.json : versions + effective conf from inside the image."""
    import argparse
    import json
    import time
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    spark = build_session()
    try:
        rec = {"versions": versions(spark), "spark_conf_effective": effective_conf(spark),
               "spark_conf_requested": SPARK_CONF, "session_start_s": round(time.perf_counter() - t0, 3),
               "identity": container_identity(), "cgroup_memory_max": _read("/sys/fs/cgroup/memory.max"),
               "cgroup_cpu_max": _read("/sys/fs/cgroup/cpu.max"), "nproc_visible": os.cpu_count()}
    finally:
        spark.stop()
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1)
    print(json.dumps(rec["versions"]))
    return 0


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def container_identity() -> dict:
    """Image / commit identity passed in by the launcher (the repo is mounted read-only without .git)."""
    return {"image_id": os.environ.get("LEM2_SPARK_IMAGE_ID", "UNKNOWN"),
            "image_tag": os.environ.get("LEM2_SPARK_IMAGE_TAG", "UNKNOWN"),
            "commit": os.environ.get("LEM2_COMMIT", "UNKNOWN"),
            "tree_clean": os.environ.get("LEM2_TREE_CLEAN", "UNKNOWN")}


if __name__ == "__main__":
    raise SystemExit(main())