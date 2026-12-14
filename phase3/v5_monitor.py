"""Process-tree RSS for owned workers; Linux procfs or optional Windows psutil."""
from __future__ import annotations

import os
from pathlib import Path
import sys


def process_tree_rss(pid):
    if sys.platform.startswith("linux"):
        seen, pending, total = set(), [int(pid)], 0
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            root = Path("/proc") / str(current)
            try:
                status = (root / "status").read_text()
                rss = next((int(line.split()[1]) * 1024 for line in status.splitlines()
                            if line.startswith("VmRSS:")), 0)
                total += rss
                for task in (root / "task").iterdir():
                    try:
                        pending.extend(int(p) for p in (task / "children").read_text().split())
                    except FileNotFoundError:
                        continue  # an individual thread exited
            except FileNotFoundError:
                if current == pid:
                    raise ProcessLookupError(pid)
                continue  # a descendant exited while sampled
        return total
    try:
        import psutil
    except ImportError as exc:
        raise RuntimeError("RSS monitoring requires psutil outside Linux") from exc
    try:
        root = psutil.Process(pid)
        return root.memory_info().rss + sum(child.memory_info().rss for child in root.children(recursive=True))
    except psutil.Error as exc:
        raise RuntimeError("unable to measure worker RSS") from exc
