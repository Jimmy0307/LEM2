"""E5 golden / trace parity of the Spark backend, plus partition / block / shuffled-order invariance and the
intra-model (DRSA extrema) checkpoint-resume test.  Fixtures only.

  python -m engines.spark.golden_parity --parts lem2 lem2_greedy prism ripper_style drsa \
         invariance shuffled resume --out-dir /out/e5

Row layout = engines.parity (_row) + Spark columns.  A row passes only if the golden payload_sha256 AND every trace
item are identical, AND every Spark-only item (support counts via Spark aggregation, client lower approximations
Spark vs cpu_dense) is identical.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from reference_baseline import golden

from .. import ENGINE_VERSION
from .. import drsa_engine as D
from .. import lem2_engine as L
from .. import trace as T
from ..parity import ITEMS_DRSA, ITEMS_EQ, _row
from ..primitives import get_backend
from ..reference_traces import CACHE, GOLD, load
from . import SPARK_ENGINE_VERSION
from . import governance as G
from .backend import SparkBackend
from .checkpoint import SimulatedAbort, Store
from .equality import pooled_training, spark_support_counts
from .session import build_session, container_identity

REPLAY = "NO (reference rules replayed from the sealed E0 trace; induction not ported)"
PARTIAL = "PARTIAL (reduct POS sizes + class lower approximations on Spark; greedy overlap counts on host cpu_dense)"
FULL = "YES (reduct POS, lower approximations and every greedy-step overlap count on Spark)"
DRSA_IND = "YES (dominance extrema / strict layers + every DOMLEM threshold count on Spark)"
BLOCKS = (1, 16, 64)
PARTITIONS = (1, 2, 7)


def _prep_sha(ds):
    """prepared_sha256 from the fixture metadata (no data load: refusals happen inside the guarded task)."""
    stem = ds.replace(":", "__", 1)
    return json.loads((Path(CACHE) / f"{stem}.json").read_text(encoding="utf-8"))["prepared_sha256"]


def _gsha(rel):
    return json.loads((GOLD / rel).read_text(encoding="utf-8"))["payload_sha256"]


ONLY: tuple = ()          # optional fixture-name substring filter (development runs); empty = all fixtures


def _fixtures_eq():
    from harness.contracts import SCENARIOS
    out = [(ds, sc, f"{ds.replace(':', '__', 1)}__seed01__{sc}") for ds in golden.FIXTURE_DATASETS for sc in SCENARIOS]
    return [x for x in out if not ONLY or any(o in x[2] for o in ONLY)]


class Runner:
    def __init__(self, spark, out_dir: Path, timeout_s: float):
        self.spark, self.out, self.timeout = spark, Path(out_dir), timeout_s
        self.out.mkdir(parents=True, exist_ok=True)
        self.jsonl = self.out / "golden_rows.jsonl"
        if self.jsonl.exists():                       # never mix runs: evidence rows are written to a fresh dir
            raise SystemExit(f"{self.jsonl} exists; use a fresh --out-dir")
        self.ident = container_identity()
        self.cpu = get_backend("cpu_dense")
        self._data = {}
        self.evidence = []

    def data(self, ds):
        if ds not in self._data:
            from harness.components import DatasetRegistry
            d = DatasetRegistry(csv_cache=CACHE).load(ds)
            G.admit(ds, len(d.frame))
            self._data[ds] = d
        return self._data[ds]

    def be(self, **kw):
        return SparkBackend(self.spark, **kw)

    def emit(self, row):
        row.update({"engine_version": ENGINE_VERSION, "spark_engine_version": SPARK_ENGINE_VERSION,
                    "commit": self.ident["commit"], "image_id": self.ident["image_id"],
                    "golden_version": golden.GOLDEN_VERSION, "spark": self.spark.version})
        with open(self.jsonl, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str) + "\n")
        print(json.dumps({k: row.get(k) for k in ("engine", "test_kind", "lane", "fixture", "mode", "block",
                                                     "partitions", "PASS", "status", "elapsed_s")}), flush=True)

    def guarded(self, label, fn, base):
        t0 = time.perf_counter()
        status, val = G.run_task(fn, label, self.spark, self.timeout, self.evidence)
        if status == "OK":
            row = {**base, **val}
            row["status"] = "PASS" if row.get("PASS") else "PARITY_FAIL"
        else:
            row = {**base, "PASS": False, "status": status, "first_divergence": val["error"][:500]}
        row["elapsed_s"] = round(time.perf_counter() - t0, 3)
        self.emit(row)
        return row

    # ------------------------------------------------------------------ equality lanes
    def _extra_eq(self, sbe, ds, sc, lane, ref):
        data = self.data(ds)
        pooled, clients, cond = pooled_training(data, sc)
        rules = T._replay_rules(ref["union_rules_in_order"])
        extra = {"item_spark_support_counts": spark_support_counts(sbe, rules, pooled, data.target) == ref["support_counts"]}
        if lane == "lem2":
            ok, n = True, 0
            for k, df in sorted(clients.items()):
                red = ref["reducts"].get(k, [])
                if not red:
                    continue
                d0 = df.reset_index(drop=True)
                codes, _ = L._codes(d0, red)
                for d in pd.unique(d0[data.target]):
                    concept = np.zeros(len(d0), bool) if pd.isna(d) else (d0[data.target] == d).to_numpy()
                    ok &= np.array_equal(sbe.class_lower_mask(codes, concept), self.cpu.class_lower_mask(codes, concept))
                    n += 1
            extra["item_client_lower_approx"] = bool(ok)
            extra["lower_approx_checks"] = n
        return extra

    def eq_fixture(self, lane, ds, sc, fx, test_kind="parity", greedy=False, partitions=2, rps=None, tps=None):
        rel = f"{lane}/{fx}.json"
        ref = load(rel)["trace"]
        gsha = _gsha(rel)
        base = {"engine": "E5", "test_kind": test_kind, "lane": lane, "fixture": fx, "partitions": partitions,
                "row_perm_seed": rps, "task_perm_seed": tps, "dataset_hash": _prep_sha(ds)}

        def work():
            sbe = self.be(partitions=partitions, greedy_on_spark=greedy, row_perm_seed=rps, task_perm_seed=tps)
            data = self.data(ds)
            if lane == "lem2":
                t, p = T.equality_run(data, lane, sc, sbe, "engine")
                ind, mode = (FULL if greedy else PARTIAL), "evaluation+induction"
            else:
                t, p = T.equality_run(data, lane, sc, sbe, "replay", ref)
                ind, mode = REPLAY, "evaluation"
            row = _row(sbe, lane, fx, mode, "", ind, ref, t, p, gsha, ITEMS_EQ)
            extra = self._extra_eq(sbe, ds, sc, lane, ref)
            row.update(extra)
            row["PASS"] = bool(row["PASS"] and all(v for k, v in extra.items() if k.startswith("item_")))
            row["spark_jobs"] = json.dumps(sbe.jobs, sort_keys=True)
            row["collects"] = len(sbe.guard.ledger)
            row["max_collect_bytes"] = max((c["bytes"] for c in sbe.guard.ledger), default=0)
            return row
        return self.guarded(f"{lane}:{fx}:{test_kind}:P{partitions}", work, base)

    def eq_kernels(self, ds, sc, fx, test_kind, partitions, rps=None, tps=None):
        """Spark kernels only (reduct POS search, client lower approximations, support counts) vs sealed trace."""
        ref = load(f"lem2/{fx}.json")["trace"]
        base = {"engine": "E5", "test_kind": test_kind, "lane": "lem2", "fixture": fx, "mode": "spark_kernels",
                "partitions": partitions, "row_perm_seed": rps, "task_perm_seed": tps,
                "dataset_hash": _prep_sha(ds),
                "induction_on_backend": "n/a (reduct + lower approx + support kernels only)"}

        def work():
            sbe = self.be(partitions=partitions, row_perm_seed=rps, task_perm_seed=tps)
            data = self.data(ds)
            _, clients, cond = pooled_training(data, sc)
            reducts = {k: list(L.select_minimum_reduct(df, cond, data.target, sbe)[0]) for k, df in clients.items()}
            row = {"item_reducts": reducts == ref["reducts"]}
            row.update(self._extra_eq(sbe, ds, sc, "lem2", ref))
            row["PASS"] = all(v for k, v in row.items() if k.startswith("item_"))
            row["first_divergence"] = "" if row["PASS"] else json.dumps({k: v for k, v in row.items() if v is False})
            row["spark_jobs"] = json.dumps(sbe.jobs, sort_keys=True)
            return row
        return self.guarded(f"lem2-kernels:{fx}:{test_kind}:P{partitions}", work, base)

    # ------------------------------------------------------------------ DRSA
    def drsa_full(self, fx, mode, block, partitions=2, test_kind="parity", rps=None, tps=None):
        rel = f"drsa_domlem/{fx}.json"
        ref, gsha = load(rel)["trace"], _gsha(rel)
        base = {"engine": "E5", "test_kind": test_kind, "lane": "drsa_domlem", "fixture": fx, "partitions": partitions,
                "row_perm_seed": rps, "task_perm_seed": tps, "dataset_hash": f"fixture:{fx}"}

        def work():
            sbe = self.be(partitions=partitions, row_perm_seed=rps, task_perm_seed=tps)
            t, p = T.drsa_run(fx, sbe, mode, block)
            row = _row(sbe, "drsa_domlem", fx, mode, block, DRSA_IND, ref, t, p, gsha, ITEMS_DRSA)
            row["spark_jobs"] = json.dumps(sbe.jobs, sort_keys=True)
            return row
        return self.guarded(f"drsa:{fx}:{mode}:{block}:{test_kind}:P{partitions}", work, base)

    def drsa_approx(self, fx, mode, block, partitions, test_kind, rps=None, tps=None, sbe_kw=None):
        ref = load(f"drsa_domlem/{fx}.json")["trace"]
        base = {"engine": "E5", "test_kind": test_kind, "lane": "drsa_domlem", "fixture": fx, "mode": f"{mode}:approx",
                "block": block, "partitions": partitions, "row_perm_seed": rps, "task_perm_seed": tps,
                "dataset_hash": f"fixture:{fx}", "induction_on_backend": "n/a (approximations only)"}

        def work():
            sbe = self.be(partitions=partitions, row_perm_seed=rps, task_perm_seed=tps, **(sbe_kw or {}))
            p = D.DrsaProblem(*_drsa_train(fx), sbe)
            apx = D.approximations(p, mode, block)
            got = {"approximation": {k: {"lower": v["lower"], "upper": v["upper"]} for k, v in apx.items()},
                   "boundary": {k: v["boundary"] for k, v in apx.items()},
                   "dominance_inconsistent": D.dominance_inconsistent(p, block)}
            row = {f"item_{k}": golden.canonical(got[k]) == golden.canonical(ref[k]) for k in got}
            row["PASS"] = all(row.values())
            row["first_divergence"] = "" if row["PASS"] else (T.first_divergence({k: ref[k] for k in got}, got) or "")
            row["spark_jobs"] = json.dumps(sbe.jobs, sort_keys=True)
            row["ckpt"] = json.dumps(sbe.ckpt)
            return row
        return self.guarded(f"drsa-approx:{fx}:{mode}:{block}:{test_kind}:P{partitions}", work, base)

    def drsa_resume(self, fx, block, k_waves, ckpt_root):
        """Fused extrema with per-target-block checkpoints: abort after k waves, resume, compare."""
        ref = load(f"drsa_domlem/{fx}.json")["trace"]
        base = {"engine": "E5", "test_kind": "resume_intra_model", "lane": "drsa_domlem", "fixture": fx,
                "mode": "fused:approx", "block": block, "partitions": 2, "dataset_hash": f"fixture:{fx}",
                "induction_on_backend": "n/a (approximations only)"}

        def work():
            cfg = {"fixture": fx, "block": block, "test": "resume", "k_waves": k_waves,
                   "run": f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{time.monotonic_ns()}"}
            store = Store(ckpt_root, self.ident["commit"], cfg)
            train, spec = _drsa_train(fx)
            first = self.be(store=store, wave_blocks=1, abort_after_waves=k_waves)
            aborted = False
            try:
                D.approximations(D.DrsaProblem(train, spec, first), "fused", block)
            except SimulatedAbort:
                aborted = True
            n_after_abort = len(store.completed())
            second = self.be(store=store, wave_blocks=1)                       # resume: skips completed blocks
            apx_r = D.approximations(D.DrsaProblem(train, spec, second), "fused", block)
            apx_u = D.approximations(D.DrsaProblem(train, spec, self.be()), "fused", block)  # uninterrupted
            third = self.be(store=store, wave_blocks=1)                        # everything from checkpoints
            p3 = D.DrsaProblem(train, spec, third)
            mn, mx = third.dominance_extrema(p3.Xo, p3.drank, block)
            cpu = self.cpu.dominance_extrema(p3.Xo, p3.drank, block)
            n_blocks = -(-len(train) // block)

            def lu(apx):
                return golden.canonical({k: {"lower": v["lower"], "upper": v["upper"]} for k, v in apx.items()})
            row = {"item_aborted_midway": aborted and 0 < n_after_abort < n_blocks,
                   "item_skipped_equals_completed": second.ckpt["loaded_blocks"] == n_after_abort,
                   "item_resume_computed_only_rest": second.ckpt["computed_blocks"] == n_blocks - n_after_abort,
                   "item_resumed_equals_uninterrupted": lu(apx_r) == lu(apx_u),
                   "item_resumed_equals_trace": lu(apx_r) == golden.canonical(ref["approximation"]),
                   "item_checkpointed_extrema_equal_cpu_dense": bool(np.array_equal(mn, cpu[0])
                                                                     and np.array_equal(mx, cpu[1])),
                   "item_full_reload_no_compute": third.ckpt["computed_blocks"] == 0,
                   "item_manifest_complete": len(store.manifest_entries()) == n_blocks,
                   "target_blocks": n_blocks, "completed_before_resume": n_after_abort,
                   "resume_loaded_blocks": second.ckpt["loaded_blocks"],
                   "resume_computed_blocks": second.ckpt["computed_blocks"], "checkpoint_dir": str(store.dir)}
            row["PASS"] = all(v for k, v in row.items() if k.startswith("item_"))
            row["first_divergence"] = "" if row["PASS"] else json.dumps({k: v for k, v in row.items() if v is False})
            return row
        return self.guarded(f"drsa-resume:{fx}:{block}", work, base)


def _drsa_fx():
    return [f for f in golden.DRSA_FIXTURES if not ONLY or any(o in f for o in ONLY)]


def _drsa_train(fx):
    from reference_baseline.drsa import adapter as A
    if fx == "GRECO2001_TABLE1":
        return A.greco_table_1_spec()
    train, _, spec = golden.synthetic_ordinal(int(fx.rsplit("_", 1)[1]))
    return train, spec


def run(parts, out_dir, timeout_s, greedy_fixtures, ckpt_root):
    spark = build_session()
    r = Runner(spark, out_dir, timeout_s)
    try:
        eq = _fixtures_eq()
        if "lem2" in parts:
            for ds, sc, fx in eq:
                r.eq_fixture("lem2", ds, sc, fx)
        if "lem2_greedy" in parts:
            for ds, sc, fx in eq:
                if fx in greedy_fixtures or "all" in greedy_fixtures:
                    r.eq_fixture("lem2", ds, sc, fx, test_kind="parity_full_spark_induction", greedy=True)
        for lane in ("prism", "ripper_style"):
            if lane in parts:
                for ds, sc, fx in eq:
                    r.eq_fixture(lane, ds, sc, fx)
        if "drsa" in parts:
            for fx in _drsa_fx():
                for mode in ("strict", "fused"):
                    for b in BLOCKS:
                        r.drsa_full(fx, mode, b)
        if "invariance" in parts:
            for ds, sc, fx in eq:
                if sc == "CENTRALIZED" or ds == "UCI20:iris":
                    for P in PARTITIONS:
                        r.eq_kernels(ds, sc, fx, "invariance_partitions", P)
            for fx in _drsa_fx():
                for mode in ("strict", "fused"):
                    for b in BLOCKS:
                        for P in PARTITIONS:
                            r.drsa_approx(fx, mode, b, P, "invariance_partitions_x_blocks")
        if "shuffled" in parts:
            for P in (2, 7):
                for ds, sc, fx in eq:
                    if sc == "CENTRALIZED":
                        r.eq_kernels(ds, sc, fx, "shuffled_order", P, rps=7, tps=13)
                for fx in _drsa_fx():
                    for mode in ("strict", "fused"):
                        r.drsa_approx(fx, mode, 16, P, "shuffled_order", rps=7, tps=13)
            for fx in _drsa_fx():
                r.drsa_full(fx, "fused", 16, 2, "shuffled_order", rps=7, tps=13)
            r.eq_fixture("lem2", "UCI20:iris", "CENTRALIZED", "UCI20__iris__seed01__CENTRALIZED", "shuffled_order",
                         partitions=7, rps=7, tps=13)
        if "resume" in parts:
            r.drsa_resume("SYNTHETIC_ORDINAL_1", 4, 4, ckpt_root)
            r.drsa_resume("GRECO2001_TABLE1", 1, 5, ckpt_root)
    finally:
        (Path(out_dir) / "evidence_failures.json").write_text(json.dumps(r.evidence, indent=1))
        spark.stop()


def write_csv(jsonl: Path, out_csv: Path):
    rows = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", nargs="+", default=["lem2", "prism", "ripper_style", "drsa"])
    ap.add_argument("--greedy-fixtures", nargs="+", default=["UCI20__iris__seed01__CENTRALIZED"])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--ckpt-root", default="/out/checkpoints/e5")
    ap.add_argument("--timeout", type=float, default=G.BENCHMARK_TIMEOUT_S)
    ap.add_argument("--only", nargs="*", default=[], help="fixture-name substrings (development runs)")
    a = ap.parse_args(argv)
    global ONLY
    ONLY = tuple(a.only)
    t0 = time.perf_counter()
    run(a.parts, a.out_dir, a.timeout, a.greedy_fixtures, a.ckpt_root)
    rows = write_csv(Path(a.out_dir) / "golden_rows.jsonl", Path(a.out_dir) / "golden_rows.csv")
    n_pass = sum(bool(x.get("PASS")) for x in rows)
    print(json.dumps({"rows": len(rows), "pass": n_pass, "fail": len(rows) - n_pass,
                      "elapsed_s": round(time.perf_counter() - t0, 1)}))
    return 0 if n_pass == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
