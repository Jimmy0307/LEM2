"""V4 EXPERIMENT: exact equivalence of the bitset LEM2 with the frozen LEM2 (rule lists identical: order, conditions,
decisions, sources). Random frames cover ties in every sort key, NaN values, mixed value types, duplicate rows,
inconsistent decisions (empty lower approximations), shuffled / non-default indexes, single-row and single-class
frames, the RuntimeError path and the empty reduct."""
from __future__ import annotations

import random
import re
import sys
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from roughset.core import induce_lem2 as frozen_lem2  # noqa: E402
from roughset.pipeline import induce_lem2_on_reduct as frozen_on_reduct  # noqa: E402
from v4.lem2_bitset import induce_lem2, induce_lem2_on_reduct  # noqa: E402
from v4.shadow import canonical  # noqa: E402


def _frame(rng: random.Random, n, m, card, classes, nan_rate=0.0, mixed=False):
    data = {}
    for j in range(m):
        vals = [f"v{rng.randrange(card)}" for _ in range(n)]
        if mixed:
            vals = [int(v[1:]) if rng.random() < 0.5 else v for v in vals]
        vals = [np.nan if rng.random() < nan_rate else v for v in vals]
        data[f"a{j}"] = vals
    data["d"] = [f"c{rng.randrange(classes)}" for _ in range(n)]
    return pd.DataFrame(data)


RAISED: dict = {}
CASES = [dict(n=n, m=m, card=card, classes=cl, nan_rate=nr, mixed=mx)
         for n in (1, 2, 7, 40, 160) for m in (1, 2, 4) for card in (2, 3, 6) for cl in (1, 2, 3)
         for nr, mx in ((0.0, False), (0.15, False), (0.0, True))]


def _seed(case) -> int:
    return zlib.crc32(repr(sorted(case.items())).encode())          # deterministic across processes


@pytest.mark.parametrize("case", CASES, ids=lambda c: "n{n}_m{m}_c{card}_k{classes}_nan{nan_rate}_mx{mixed}".format(**c))
def test_random_frames_identical(case):
    rng = random.Random(_seed(case))
    for rep in range(4):
        df = _frame(rng, **case)
        cols = [c for c in df.columns if c != "d"]
        rng.shuffle(cols)
        sub = cols[:rng.randint(1, len(cols))]
        if rep % 2:
            df = df.sample(frac=1.0, random_state=rep).set_index(pd.Index(range(100, 100 + len(df))))
        try:
            want = canonical(frozen_lem2(df, sub, "d", source="s"))
        except Exception as exc:        # the frozen code's own failures (e.g. pandas groupby on NaN) must be reproduced
            with pytest.raises(type(exc), match=re.escape(str(exc))):
                induce_lem2(df, sub, "d", source="s")
            RAISED[type(exc).__name__] = RAISED.get(type(exc).__name__, 0) + 1
            continue
        assert canonical(induce_lem2(df, sub, "d", source="s")) == want


@pytest.mark.parametrize("n,classes", [(0, 1), (5, 1), (5, 2)])
def test_empty_reduct_identical(n, classes):
    rng = random.Random(n * 10 + classes)
    df = _frame(rng, n, 2, 2, classes) if n else pd.DataFrame({"a0": [], "d": []})
    assert canonical(induce_lem2_on_reduct(df, [], "d", "s")) == canonical(frozen_on_reduct(df, [], "d", "s"))


def test_numeric_and_float_columns_identical():
    rng = np.random.default_rng(7)
    df = pd.DataFrame({"x": rng.integers(0, 5, 300), "y": rng.integers(0, 3, 300).astype(float),
                       "z": rng.choice([0.5, 1.5, np.nan], 300), "d": rng.integers(0, 3, 300)})
    for cols in (["x"], ["x", "y"], ["z", "x", "y"], ["y", "z"]):
        assert canonical(induce_lem2(df, cols, "d")) == canonical(frozen_lem2(df, cols, "d"))


def test_categorical_dtype_identical():
    rng = np.random.default_rng(11)
    df = pd.DataFrame({"x": pd.Categorical(rng.choice(["lo", "mid", "hi"], 200)),
                       "y": pd.Categorical(rng.choice(["a", "b"], 200)), "d": rng.choice(["p", "q"], 200)})
    assert canonical(induce_lem2(df, ["x", "y"], "d")) == canonical(frozen_lem2(df, ["x", "y"], "d"))
