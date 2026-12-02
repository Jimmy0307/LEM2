"""Append-only checkpoint store (never overwrites; version mismatch -> new directory).

Layout:  <root>/<format>__<commit>__<config12>[__vN]/
            META.json          written once (exclusive create); format, commit, config and code_sha256 (hash of the
                               engines/ + reference_baseline/ sources) -> any mismatch opens a new __vN directory
            manifest.jsonl     append-only, one JSON line per completed task (task_hash, file, file_sha256)
            tasks/<task_hash>.json   one result per task, published atomically: write tmp -> os.link(tmp, final)
                                      (link fails if the final file exists, so a valid result is never overwritten)
            quarantine/        invalid leftovers (bad self-hash) moved aside under a unique name before republishing
A task counts as completed only if its file exists, its embedded content_sha256 matches its body, and (when listed)
its file hash equals the manifest's file_sha256.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

CHECKPOINT_FORMAT = "spark-ckpt-v1"


class SimulatedAbort(RuntimeError):
    """Deliberate stop after k tasks / blocks (resume test)."""


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def task_hash(**key) -> str:
    """Hash of (algorithm, fixture, config, input sha, code commit, ...)."""
    return hashlib.sha256(canonical(key).encode()).hexdigest()


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def publish(path: Path, obj: dict) -> bool:
    """Atomically create `path` with obj (+content_sha256).  Returns False if it already exists (never overwritten)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = dict(obj)
    body["content_sha256"] = hashlib.sha256(canonical(obj).encode()).hexdigest()
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{time.monotonic_ns()}")
    with open(tmp, "x", encoding="utf-8") as fh:
        fh.write(canonical(body))
        fh.flush()
        os.fsync(fh.fileno())
    try:
        for _ in range(2):
            try:
                os.link(tmp, path)
                return True
            except FileExistsError:
                if read_valid(path) is not None:
                    return False                      # a valid result exists: never overwritten
                quarantine(path)                      # invalid leftover: moved aside (kept as evidence), retry once
        return False
    finally:
        os.unlink(tmp)


def quarantine(path: Path) -> Path:
    """Move an invalid checkpoint file aside under <store>/quarantine/ (unique name; nothing is overwritten)."""
    q = Path(path).parent.parent / "quarantine"
    q.mkdir(exist_ok=True)
    dst = q / f"{Path(path).name}.invalid-{os.getpid()}-{time.monotonic_ns()}"
    os.rename(path, dst)
    return dst


def source_sha256() -> str:
    """Hash of the code that produces checkpointed results (engines/ and reference_baseline/ Python sources)."""
    root = Path(__file__).resolve().parents[2]
    h = hashlib.sha256()
    for sub in ("engines", "reference_baseline"):
        for p in sorted((root / sub).rglob("*.py")):
            h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def read_valid(path: Path) -> Optional[dict]:
    try:
        body = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(body, dict):
        return None
    sha = body.pop("content_sha256", None)
    if sha != hashlib.sha256(canonical(body).encode()).hexdigest():
        return None
    return body


class Store:
    def __init__(self, root, commit: str, config: dict):
        if not commit or commit == "UNKNOWN":
            raise ValueError("checkpoint store needs a known code commit (run through docker/spark/run_spark.sh)")
        config = json.loads(canonical(config))           # JSON-normal form, so META round-trips exactly
        # code_sha256: any source change (also uncommitted edits at the same HEAD) -> META mismatch -> new directory
        self.meta = {"format": CHECKPOINT_FORMAT, "commit": commit, "config": config, "code_sha256": source_sha256()}
        cfg12 = hashlib.sha256(canonical(config).encode()).hexdigest()[:12]
        base = Path(root) / f"{CHECKPOINT_FORMAT}__{commit}__{cfg12}"
        self.dir = self._claim(base)
        self.tasks = self.dir / "tasks"
        self.tasks.mkdir(exist_ok=True)
        self.manifest = self.dir / "manifest.jsonl"

    def _claim(self, base: Path) -> Path:
        cand, v = base, 1
        while True:
            meta = cand / "META.json"
            if not cand.exists():
                cand.mkdir(parents=True)
                with open(meta, "x", encoding="utf-8") as fh:
                    fh.write(canonical(self.meta))
                return cand
            try:
                same = json.loads(meta.read_text(encoding="utf-8")) == self.meta
            except (OSError, ValueError):
                same = False
            if same:
                return cand
            v += 1                                   # version mismatch: never reuse / overwrite -> new directory
            cand = base.with_name(f"{base.name}__v{v}")

    # ------------------------------------------------------------------ tasks
    def path(self, h: str) -> Path:
        return self.tasks / f"{h}.json"

    def completed(self) -> Dict[str, dict]:
        """Valid task files (self-hash OK); a file listed in the manifest must also match its listed file_sha256."""
        listed = self.manifest_entries()
        out = {}
        for p in sorted(self.tasks.glob("*.json")):
            body = read_valid(p)
            if body is None or body.get("task_hash") != p.stem:
                continue
            if p.stem in listed and listed[p.stem]["file_sha256"] != file_sha256(p):
                continue
            out[p.stem] = body
        return out

    def manifest_entries(self) -> Dict[str, dict]:
        out = {}
        self.torn_lines = 0
        if self.manifest.exists():
            for line in self.manifest.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        rec = json.loads(line)
                    except ValueError:                # torn line after a kill during append: ignored, counted
                        self.torn_lines += 1
                        continue
                    out.setdefault(rec["task_hash"], rec)
        return out

    def append_manifest(self, h: str, note: str = "") -> bool:
        """Append one line for a validated task file unless already listed (append-only, single writer)."""
        if h in self.manifest_entries():
            return False
        p = self.path(h)
        if read_valid(p) is None:
            raise RuntimeError(f"refusing to list an invalid checkpoint: {p}")
        rec = {"task_hash": h, "file": f"tasks/{p.name}", "file_sha256": file_sha256(p),
               "listed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note}
        lead = ""
        if self.manifest.exists() and self.manifest.stat().st_size:
            with open(self.manifest, "rb") as fh:
                fh.seek(-1, os.SEEK_END)
                lead = "" if fh.read(1) == b"\n" else "\n"       # never glue onto a torn last line
        with open(self.manifest, "a", encoding="utf-8") as fh:
            fh.write(lead + canonical(rec) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        return True

    def adopt_orphans(self) -> int:
        """Validated task files written by executors before an interruption but not yet listed."""
        listed = self.manifest_entries()
        n = 0
        for h in self.completed():
            if h not in listed:
                n += self.append_manifest(h, "adopted_after_interrupt")
        return n
