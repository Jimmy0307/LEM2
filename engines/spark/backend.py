"""SparkBackend: the integer-count part of the compute-primitive contract on Spark (local[2]).

Row sets, set algebra and boolean matching are host-side dense NumPy (inherited from `CpuDense`: they carry no
counting and are needed row-by-row by the host decision code).  The integer primitives below run as Spark jobs and
return only aggregated, bounded results through `CollectGuard`:

  positive_region_size   DataFrame groupBy(codes).agg(min y, max y, count) -> sum of counts of pure groups (1 row)
  class_lower_mask       count-based: groupBy(codes).agg(count, sum concept) -> keys of groups with count == sum
                         (<= #groups rows); the host maps its own rows to those keys
  threshold_counts       per-chunk partial (total, hits) int64[T] -> integer sum
  support_counts         per-rule |antecedent & [y == decision]| partials -> integer sum (equality support)
  popcount_and_many      (greedy LEM2 step, only if greedy_on_spark) per-chunk overlap partials -> integer sum
  dominance_extrema      (target_block, source_block) tile tasks -> reduceByKey(min, max) per target block;
                         optional per-target-block checkpoints (resume)
  dominance_layer        tile tasks -> reduceByKey(integer sums of violation / meet counts) per target block

Determinism: inputs can be shuffled (row_perm_seed) and partition assignment permuted (task_perm_seed); row-level
outputs are mapped back by row id.  Nothing but integer sum / min / max combines partials.
"""
from __future__ import annotations

import hashlib
from functools import partial

import numpy as np

from ..primitives.cpu_dense import CpuDense
from . import governance as G
from . import kernels as KS
from .checkpoint import SimulatedAbort, publish, task_hash
from .guard import CollectGuard


def _sha(*arrays) -> str:
    h = hashlib.sha256()
    for a in arrays:
        a = np.ascontiguousarray(a)
        h.update(str(a.dtype).encode() + str(a.shape).encode() + a.tobytes())
    return h.hexdigest()


class SparkBackend(CpuDense):
    name, device, representation = "spark_local2", "spark", "dense_bool_host+spark_integer_counts"

    def __init__(self, spark, partitions: int = 2, block: int = 64, greedy_on_spark: bool = False,
                 row_perm_seed: int | None = None, task_perm_seed: int | None = None,
                 guard: CollectGuard | None = None, store=None, wave_blocks: int | None = None,
                 abort_after_waves: int | None = None):
        super().__init__(block=block)
        if int(partitions) < 1 or int(block) < 1 or (wave_blocks is not None and int(wave_blocks) < 1):
            raise ValueError("partitions, block and wave_blocks must be >= 1")
        self.spark, self.sc = spark, spark.sparkContext
        self.partitions = int(partitions)
        self.greedy_on_spark = bool(greedy_on_spark)
        self.row_perm_seed, self.task_perm_seed = row_perm_seed, task_perm_seed
        self.guard = guard or CollectGuard()
        self.store, self.wave_blocks, self.abort_after_waves = store, wave_blocks, abort_after_waves
        self.jobs = {}
        self.ckpt = {"loaded_blocks": 0, "computed_blocks": 0, "published": 0}

    # ------------------------------------------------------------------ distribution helpers
    def _count(self, prim):
        self.jobs[prim] = self.jobs.get(prim, 0) + 1

    def _perm(self, n):
        if self.row_perm_seed is None:
            return np.arange(n)
        return np.random.default_rng([self.row_perm_seed, n]).permutation(n)

    def _row_chunks(self, n):
        return np.array_split(self._perm(n), self.partitions)

    def _parallelize(self, items):
        items = list(items)
        if self.task_perm_seed is not None:
            order = np.random.default_rng([self.task_perm_seed, len(items)]).permutation(len(items))
            items = [items[i] for i in order]
        return self.sc.parallelize(items, self.partitions)

    def _codes_df(self, codes, extra_name, extra):
        from pyspark.sql.types import LongType, StructField, StructType
        n, k = codes.shape
        cols = [f"c{j}" for j in range(k)]
        schema = StructType([StructField("rid", LongType(), False), StructField(extra_name, LongType(), False)]
                            + [StructField(c, LongType(), False) for c in cols])
        c64, e64 = codes.astype(np.int64), np.asarray(extra).astype(np.int64)
        chunks = [(ids, e64[ids], c64[ids]) for ids in self._row_chunks(n)]
        return self.spark.createDataFrame(self._parallelize(chunks).flatMap(KS.expand_rows), schema), cols

    # ------------------------------------------------------------------ integer support
    def positive_region_size(self, codes, y) -> int:
        from pyspark.sql import functions as F
        codes, y = np.asarray(codes), np.asarray(y)
        n = int(y.shape[0])
        G.admit_rows(n, "positive_region_size")
        if n == 0:
            return 0
        self._count("positive_region_size")
        df, cols = self._codes_df(codes, "y", y)
        agg = df.groupBy(*cols).agg(F.min("y").alias("lo"), F.max("y").alias("hi"), F.count(F.lit(1)).alias("n"))
        pos = agg.where(F.col("lo") == F.col("hi")).agg(F.sum("n").alias("pos"))
        (row,) = self.guard.collect_df("positive_region_size", pos, 1, 16)
        return int(row[0] or 0)

    def class_lower_mask(self, codes, concept):
        from pyspark.sql import functions as F
        codes = np.asarray(codes)
        n, k = codes.shape
        G.admit_rows(n, "class_lower_mask")
        if n == 0:
            return np.zeros(0, dtype=bool)
        self._count("class_lower_mask")
        inside = self.to_bool(concept).astype(np.int64)
        df, cols = self._codes_df(codes, "inside", inside)
        pure = (df.groupBy(*cols).agg(F.count(F.lit(1)).alias("n"), F.sum("inside").alias("ins"))
                .where(F.col("n") == F.col("ins")).select(*cols))
        keys = set(self.guard.collect_df("class_lower_mask.pure_groups", pure, n, 8 * max(k, 1)))
        return np.fromiter((tuple(r) in keys for r in codes.tolist()), dtype=bool, count=n)

    def threshold_counts(self, values, thresholds, op, cover, target):
        values = np.asarray(values)
        n = int(values.shape[0])
        G.admit_rows(n, "threshold_counts")
        if op not in (">=", "<="):
            raise ValueError(op)
        thr = np.asarray(thresholds, dtype=values.dtype)
        if thr.shape[0] == 0:
            z = np.zeros(0, dtype=np.int64)
            return z, z.copy()
        self._count("threshold_counts")
        cov, tgt = self.to_bool(cover), self.to_bool(target)
        chunks = [(values[ids], cov[ids], tgt[ids]) for ids in self._row_chunks(n)]
        rdd = self._parallelize(chunks).map(partial(KS.threshold_chunk, thr=thr, op=op))
        tot, hit = self.guard.reduce_rdd("threshold_counts", rdd, KS.add_arrays, 2 * 8 * thr.shape[0] + 512)
        return tot.astype(np.int64), hit.astype(np.int64)

    def support_counts(self, codes, rules, y_codes, decision_codes):
        """Equality support |antecedent(r) & [y == decision(r)]| per rule (rules as in equality_match)."""
        codes, y = np.asarray(codes), np.asarray(y_codes)
        n = int(y.shape[0])
        G.admit_rows(n, "support_counts")
        if len(rules) == 0:
            return np.zeros(0, dtype=np.int64)
        self._count("support_counts")
        dec = np.asarray(decision_codes, dtype=np.int64)
        chunks = [(codes[ids], y[ids]) for ids in self._row_chunks(n)]
        rdd = self._parallelize(chunks).map(partial(KS.support_chunk, rules=[list(r) for r in rules],
                                                    decision_codes=dec))
        (out,) = self.guard.reduce_rdd("support_counts", rdd, KS.add_arrays, 8 * len(rules) + 512)
        return out.astype(np.int64)

    def popcount_and_many(self, stack, s, t=None):
        if not self.greedy_on_spark or stack.shape[0] == 0:
            return super().popcount_and_many(stack, s, t)
        n = int(stack.shape[1])
        G.admit_rows(n, "popcount_and_many")
        self._count("popcount_and_many")
        sb = self.to_bool(s)
        tb = None if t is None else self.to_bool(t)
        chunks = [(stack[:, ids], sb[ids], None if tb is None else tb[ids]) for ids in self._row_chunks(n)]
        rdd = self._parallelize(chunks).map(KS.overlap_chunk)
        res = self.guard.reduce_rdd("popcount_and_many", rdd, KS.add_arrays, 2 * 8 * stack.shape[0] + 512)
        return res[0] if t is None else (res[0], res[1])

    # ------------------------------------------------------------------ dominance
    def _tiles_job(self, name, fn, Xo, aux, targets, sources, block, combine, bytes_per_row):
        bX, bA = self.sc.broadcast(Xo), self.sc.broadcast(aux)
        try:
            tiles = [(a, c) for a in targets for c in sources]
            rdd = (self._parallelize(tiles).map(lambda t: fn(bX.value, bA.value, t[0], t[1], block))
                   .reduceByKey(combine, numPartitions=self.partitions))
            return dict(self.guard.collect_rdd(name, rdd, len(targets), bytes_per_row))
        finally:
            bX.destroy()
            bA.destroy()

    def dominance_extrema(self, Xo, rank, block=None):
        Xo, rank = np.asarray(Xo), np.asarray(rank).astype(np.int32)
        n = int(Xo.shape[0])
        G.admit_rows(n, "dominance_extrema")
        block = int(block or self.block)
        perm = self._perm(n)
        Xp, rp = np.ascontiguousarray(Xo[perm]), np.ascontiguousarray(rank[perm])
        targets = list(range(0, n, block))
        key = {"kind": "dominance_extrema_target_block", "input_sha256": _sha(Xp, rp), "block": block,
               "row_perm_seed": self.row_perm_seed}
        done = {}
        if self.store is not None:
            valid = self.store.completed()                      # self-hash + manifest file hash verified
            for a in targets:
                body = valid.get(task_hash(**key, target=a))
                if body is not None:
                    done[a] = (np.asarray(body["min"], dtype=np.int32), np.asarray(body["max"], dtype=np.int32))
            self.ckpt["loaded_blocks"] += len(done)
        remaining = [a for a in targets if a not in done]
        wave = len(remaining) if (self.store is None or not self.wave_blocks) else int(self.wave_blocks)
        for wi, start in enumerate(range(0, len(remaining), max(wave, 1))):
            part = remaining[start:start + wave]
            self._count("dominance_extrema")
            got = self._tiles_job("dominance_extrema", KS.extrema_tile, Xp, rp, part, targets, block, KS.min_max,
                                  8 * block + 64)
            if set(got) != set(part):
                raise RuntimeError("dominance_extrema: missing target blocks in Spark result")
            for a in part:
                done[a] = got[a]
                self.ckpt["computed_blocks"] += 1
                if self.store is not None:
                    h = task_hash(**key, target=a)
                    if publish(self.store.path(h), {"task_hash": h, **key, "target": a,
                                                    "min": got[a][0].tolist(), "max": got[a][1].tolist()}):
                        self.ckpt["published"] += 1
                        self.store.append_manifest(h, "dominance_extrema target block")
            more = start + wave < len(remaining)
            if self.abort_after_waves is not None and wi + 1 >= self.abort_after_waves and more:
                raise SimulatedAbort(f"deliberate stop after {wi + 1} wave(s) of target blocks")
        mn_p = np.concatenate([done[a][0] for a in targets]) if targets else np.zeros(0, np.int32)
        mx_p = np.concatenate([done[a][1] for a in targets]) if targets else np.zeros(0, np.int32)
        mn, mx = np.empty(n, dtype=np.int32), np.empty(n, dtype=np.int32)
        mn[perm], mx[perm] = mn_p, mx_p
        if bool((mn == KS.INT32_MAX).any()) or bool((mx < 0).any()):
            raise AssertionError("reflexivity violated: every object must dominate itself")
        return mn, mx

    def dominance_layer(self, Xo, union, sense, block=None):
        Xo = np.asarray(Xo)
        n = int(Xo.shape[0])
        G.admit_rows(n, "dominance_layer")
        if sense not in ("upward", "downward"):
            raise ValueError(sense)
        block = int(block or self.block)
        perm = self._perm(n)
        Xp, up = np.ascontiguousarray(Xo[perm]), np.ascontiguousarray(self.to_bool(union)[perm])
        targets = list(range(0, n, block))
        self._count("dominance_layer")
        got = self._tiles_job("dominance_layer", KS.layer_tile, Xp, up, targets, targets, block, KS.add_arrays,
                              4 * 8 * block + 64) if n else {}
        if n:
            vp, mp, vm, mm = (np.concatenate([got[a][i] for a in targets]) for i in range(4))
        else:
            vp = mp = vm = mm = np.zeros(0, dtype=np.int64)
        if sense == "upward":
            lo_p, up_p = vp == 0, mm > 0
        else:
            lo_p, up_p = vm == 0, mp > 0
        lower, upper = np.empty(n, dtype=bool), np.empty(n, dtype=bool)
        lower[perm], upper[perm] = lo_p, up_p
        return lower, upper
