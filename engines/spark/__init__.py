"""Spark backend (small-fixture exact parity only, 2026-12-02).

Two engines, both run only inside the dedicated container (`docker/spark/`), Spark master exactly `local[2]`:

  E4  Spark Reference (inter-model): the UNMODIFIED reference fixture builders run as Spark tasks
      (`golden.equality_fixture`, `golden.drsa_fixture`, replayed PRISM / RIPPER-style traces).  The driver collects
      only sealed payload / trace SHA-256 strings, never row data.   -> `engines.spark.e4_reference`
  E5  Spark Blockwise (intra-model): `SparkBackend` computes the integer-count primitives of the exact-engine
      contract (POS size, count-based lower approximation, threshold counts, equality support counts, greedy
      overlap counts, blockwise dominance extrema / strict layer) with Spark jobs that reduce by integer
      sum / min / max only.  Every decision (rule selection, tie order, stopping) stays on the host in the
      existing `engines.lem2_engine` / `engines.drsa_engine` code.  Partitions never learn rules.
                                                                       -> `engines.spark.backend`

Governance (`engines.spark.governance`): > 5,000 rows and the two EXCLUDED_RESOURCE_LIMIT datasets are refused
before any Spark job; every driver collect is bounded (`engines.spark.guard`); per-test 120 s / benchmark 600 s.
There is no remote cluster: the remote gate is BLOCKED_EXTERNAL_RESOURCE.
"""
SPARK_ENGINE_VERSION = "spark-backend-v1-20261202"
REMOTE_CLUSTER_GATE = "BLOCKED_EXTERNAL_RESOURCE"
