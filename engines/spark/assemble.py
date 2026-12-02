"""Assemble the Spark deliverables from one evidence run directory (inside the container, no Spark needed).

  python -m engines.spark.assemble --run /out --final /out/final --build-log <host path>

Inputs (all produced by docker/spark/evidence_run.sh): e5/golden_rows.jsonl, primitives/spark_primitive_parity.csv,
e4_main/, e4_kill/, e4_stop/, measure/*.json, launcher/*.json, versions.json.
Outputs: spark_golden_parity.csv, spark_primitive_parity.csv, spark_resource_usage.csv, SPARK_CONTAINER_MANIFEST.json.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

from . import REMOTE_CLUSTER_GATE, SPARK_ENGINE_VERSION
from .governance import BENCHMARK_TIMEOUT_S, MAX_ROWS, NEVER_ON_SPARK_LOCAL, TEST_TIMEOUT_S
from .guard import COLLECT_BUDGET_BYTES
from .measure import WORKLOADS
from .session import SPARK_CONF

DOCKER = Path(__file__).resolve().parents[2] / "docker" / "spark"
FIXTURE_SET = {"e4": "40 fixtures: lem2/prism/ripper_style x {iris,haberman,bupa} x 4 scenarios + 4 DRSA",
               "e5_lem2_partial": "lem2 x {iris,haberman,bupa} x 4 scenarios (12)",
               "e5_lem2_full_iris": "lem2 UCI20:iris CENTRALIZED (prepared_sha256 in fixture_data/UCI20__iris.json)",
               "e5_drsa_fused16": "4 DRSA fixtures (GRECO2001_TABLE1, SYNTHETIC_ORDINAL_1..3), fused, block 16"}


def _j(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def e4_resume_row(kind, interrupted, resumed, reference, kill_record=None):
    row = {"engine": "E4", "test_kind": kind, "lane": "all (40 inter-model tasks)", "fixture": "all",
           "mode": "checkpoint_resume", "dataset_hash": "all fixtures (see E4 parity rows)"}
    if not (resumed and reference):
        row.update(PASS=False, status="NOT_RUN", first_divergence="missing resumed or reference summary")
        return row
    skipped = resumed["completed_before"]
    row.update({
        "completed_before_resume": skipped, "adopted_orphans_on_resume": resumed["adopted_orphans"],
        "executed_on_resume": resumed["executed_now"], "tasks": resumed["tasks"],
        "item_interrupted_midway": 0 < skipped < resumed["tasks"],
        "item_skipped_plus_executed_equals_all": skipped + resumed["executed_now"] == resumed["tasks"],
        "item_final_shas_equal_uninterrupted": resumed["final"] == reference["final"],
        "item_manifest_complete": resumed["manifest_lines"] == resumed["tasks"],
        "commit": resumed.get("commit"), "image_id": resumed.get("image_id"), "checkpoint_dir": resumed["store"]})
    if kill_record is not None:
        row.update({f"kill_{k}": v for k, v in kill_record.items()})
        row["item_skipped_equals_files_after_kill"] = skipped == kill_record["files_after_kill"]
        row["item_killed_run_exit_137"] = kill_record["killed_run_exit_code"] == 137
    if interrupted is not None:
        row["item_stopped_after_k"] = interrupted["executed_now"] == interrupted.get("stop_after")
    row["PASS"] = all(v for k, v in row.items() if k.startswith("item_"))
    row["status"] = "PASS" if row["PASS"] else "FAIL"
    return row


def golden_rows(run: Path):
    rows = [json.loads(x) for x in (run / "e5" / "run" / "golden_rows.jsonl").read_text(encoding="utf-8").splitlines() if x]
    e4 = _j(run / "e4_main" / "e4_rows.json") or []
    rows += e4
    ref = _j(run / "e4_main" / "e4_summary.json")
    rows.append(e4_resume_row("resume_inter_model_sigkill", None, _j(run / "e4_kill" / "resumed_run" / "e4_summary.json"),
                              ref, _j(run / "e4_kill" / "kill_record.json")))
    rows.append(e4_resume_row("resume_inter_model_deliberate_stop", _j(run / "e4_stop" / "stopped_run" / "e4_summary.json"),
                              _j(run / "e4_stop" / "resumed_run" / "e4_summary.json"), ref))
    return rows


def resource_rows(run: Path, meta: dict):
    rows = []
    for w in WORKLOADS:
        m = _j(run / "measure" / f"{w}.json")
        lau = _j(run / "launcher" / f"measure_{w}.json")
        row = {"engine": "E4" if w == "e4" else "E5", "workload": w, "dataset_hash": FIXTURE_SET[w]}
        if m is None:
            row.update(status="NOT_RUN", measurement_method="", timeout_s=BENCHMARK_TIMEOUT_S)
        else:
            row.update(cold_s=m.get("cold_s"), warm_median_s=m.get("warm_median_s"),
                       warm_runs_s=json.dumps(m.get("warm_runs_s")), session_start_s=m.get("session_start_s"),
                       e2e_s=lau.get("e2e_wall_s") if lau else None, peak_ram_bytes=m.get("peak_ram_bytes"),
                       measurement_method=m.get("measurement_method") + "; e2e = docker run wall time (launcher)",
                       timeout_s=m.get("timeout_s"), status=m.get("status"),
                       golden_match=json.dumps([r["golden_match"] for r in m.get("runs", [])]),
                       fixtures_per_run=(m.get("runs") or [{}])[0].get("fixtures"),
                       commit=m.get("commit"), image_id=m.get("image_id"))
        rows.append({**meta, **row})
    return rows


def write_csv(path: Path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--final", required=True)
    ap.add_argument("--build-log", required=True)
    ap.add_argument("--image-tag", required=True)
    ap.add_argument("--image-id", required=True)
    a = ap.parse_args(argv)
    run, final = Path(a.run), Path(a.final)
    final.mkdir(parents=True, exist_ok=True)
    g = golden_rows(run)
    write_csv(final / "spark_golden_parity.csv", g)
    shutil.copyfile(run / "primitives" / "spark_primitive_parity.csv", final / "spark_primitive_parity.csv")
    ver = _j(run / "versions.json") or {}
    meta = {"spark_engine_version": SPARK_ENGINE_VERSION}
    write_csv(final / "spark_resource_usage.csv", resource_rows(run, meta))
    with open(final / "spark_primitive_parity.csv", encoding="utf-8") as fh:
        prim = list(csv.DictReader(fh))
    manifest = {
        "spark_engine_version": SPARK_ENGINE_VERSION,
        "image": {"tag": a.image_tag, "id": a.image_id,
                  "base": "python:3.12.3-slim-bookworm@sha256:afc139a0a640942491ec481ad8dda10f2c5b753f5c969393b12480155fe15a63",
                  "jdk_package": "openjdk-17-jdk-headless=17.0.21.1+2-1~deb12u1 (Debian bookworm-security)"},
        "dockerfile": {"path": "docker/spark/Dockerfile", "sha256": _sha(DOCKER / "Dockerfile")},
        "lock_file": {"path": "docker/spark/requirements-spark.lock", "sha256": _sha(DOCKER / "requirements-spark.lock")},
        "build_log": a.build_log,
        "versions_inside_container": ver.get("versions"),
        "spark_conf_effective": ver.get("spark_conf_effective"), "spark_conf_requested": SPARK_CONF,
        "cgroup_inside_container": {"memory.max": ver.get("cgroup_memory_max"), "cpu.max": ver.get("cgroup_cpu_max")},
        "docker_run_limits": {"memory": "4g", "memory_swap": "4g (no swap)", "cpus": 2, "pids_limit": 1024,
                              "network": "none (loopback only)", "repo_mount": "/work read-only",
                              "output_mount": "/out read-write", "init": True, "rm": True,
                              "launcher": "docker/spark/run_spark.sh"},
        "governance": {"max_rows": MAX_ROWS, "never_on_spark_local": sorted(NEVER_ON_SPARK_LOCAL),
                       "driver_collect_budget_bytes": COLLECT_BUDGET_BYTES, "per_test_timeout_s": TEST_TIMEOUT_S,
                       "benchmark_timeout_s": BENCHMARK_TIMEOUT_S, "max_retries_infra_only": 1},
        "commit": (ver.get("identity") or {}).get("commit"), "tree_clean": (ver.get("identity") or {}).get("tree_clean"),
        "remote_cluster_gate": {"status": REMOTE_CLUSTER_GATE,
                                "reason": "no remote Spark cluster available; no paid resources requested"},
        "summary": {"golden_rows": len(g), "golden_pass": sum(str(r.get("PASS")) == "True" for r in g),
                    "primitive_rows": len(prim), "primitive_pass": sum(r["PASS"] == "True" for r in prim)},
    }
    (final / "SPARK_CONTAINER_MANIFEST.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps(manifest["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
