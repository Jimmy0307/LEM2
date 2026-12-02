"""Bounded driver collects (fail closed).

Every value that reaches the driver passes through `CollectGuard`:
  1. before the collect, the caller states an analytic upper bound on rows and bytes; the guard refuses
     (CollectBudgetExceeded) if either exceeds the budget (default 256 MiB, matching spark.driver.maxResultSize,
     and a row-count bound);
  2. DataFrame collects use `limit(rows_bound + 1)`, so even a wrong bound can never pull more than one extra row,
     and the guard fails closed when the extra row appears;
  3. after the collect, the pickled size of what arrived is measured and checked against the stated byte bound.
A ledger of every collect (name, rows, bytes) is kept for evidence.
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from typing import List

COLLECT_BUDGET_BYTES = 256 * 1024 * 1024
COLLECT_ROW_BOUND = 1_000_000
ROW_OVERHEAD_BYTES = 256          # generous per-row pickling / Row-object overhead used in analytic bounds


class CollectBudgetExceeded(RuntimeError):
    """A driver collect would exceed (or did exceed) its bounded size: the task stops, nothing is retried."""


@dataclass
class CollectGuard:
    budget_bytes: int = COLLECT_BUDGET_BYTES
    row_bound: int = COLLECT_ROW_BOUND
    ledger: List[dict] = field(default_factory=list)

    # ------------------------------------------------------------------ planning
    def plan(self, name: str, rows: int, bytes_: int) -> None:
        if rows > self.row_bound:
            raise CollectBudgetExceeded(f"{name}: planned {rows} rows > row bound {self.row_bound}")
        if bytes_ > self.budget_bytes:
            raise CollectBudgetExceeded(f"{name}: planned {bytes_} bytes > driver collect budget {self.budget_bytes}")

    def _record(self, name, rows_bound, bytes_bound, obj, n_rows):
        size = len(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL))
        self.ledger.append({"name": name, "rows": n_rows, "rows_bound": rows_bound, "bytes": size,
                            "bytes_bound": bytes_bound})
        if size > bytes_bound:
            raise CollectBudgetExceeded(f"{name}: received {size} bytes > stated bound {bytes_bound}")

    # ------------------------------------------------------------------ collects
    def collect_df(self, name: str, df, rows_bound: int, bytes_per_row: int):
        bytes_bound = rows_bound * (bytes_per_row + ROW_OVERHEAD_BYTES) + 4096
        self.plan(name, rows_bound, bytes_bound)
        rows = df.limit(rows_bound + 1).collect()
        if len(rows) > rows_bound:
            raise CollectBudgetExceeded(f"{name}: more than {rows_bound} result rows (fail closed)")
        out = [tuple(r) for r in rows]
        self._record(name, rows_bound, bytes_bound, out, len(out))
        return out

    def collect_rdd(self, name: str, rdd, rows_bound: int, bytes_per_row: int):
        """Collect a keyed/aggregated RDD whose row count is bounded analytically (take(bound + 1) fails closed)."""
        bytes_bound = rows_bound * (bytes_per_row + ROW_OVERHEAD_BYTES) + 4096
        self.plan(name, rows_bound, bytes_bound)
        if rows_bound + 1 >= 2 ** 31:
            raise CollectBudgetExceeded(f"{name}: row bound {rows_bound} too large for a bounded take")
        rows = rdd.take(rows_bound + 1)
        if len(rows) > rows_bound:
            raise CollectBudgetExceeded(f"{name}: more than {rows_bound} result rows (fail closed)")
        self._record(name, rows_bound, bytes_bound, rows, len(rows))
        return rows

    def reduce_rdd(self, name: str, rdd, fn, bytes_bound: int):
        """Single aggregated value (rdd.reduce with an integer-only, order-independent fn).

        The bound is analytic (fixed-length integer arrays); each partition's partial has the same shape, so the
        driver receives <= partitions x bound bytes, additionally capped by spark.driver.maxResultSize."""
        bytes_bound = int(bytes_bound) + 4096
        self.plan(name, 1, bytes_bound)
        val = rdd.reduce(fn)
        self._record(name, 1, bytes_bound, val, 1)
        return val
