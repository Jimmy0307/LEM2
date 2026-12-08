"""Reproducible profile of one V3 arm (C0: LEM2 without reduct) on BENCH:openml_42769_n10000, F16, seed 1, 60_20_20.
Read-only; writes only the profile output given on the command line."""
import cProfile
import io
import json
import pickle
import pstats
import sys
import time

sys.path.insert(0, "/home/user/lem2_v3")
from phase3 import runner as R  # noqa: E402
from phase3.controls import BudgetDisc, fit_control, make_layout  # noqa: E402
from phase3.exec_config import OPTS  # noqa: E402
from phase3.orderings import budget_features, order_features  # noqa: E402

sample, k, arm, out = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
full = pickle.load(open(sample, "rb"))
base = make_layout(full.frame.copy(), full.target, 1, "60_20_20")
c0, k0 = R.types_for(full, base.train, full.features)
ordered, _ = order_features("SOURCE", full.features, 1, base.train, c0, k0, full.target)
feats = budget_features("SOURCE", ordered, k)
keep = feats + [full.target, "__row_id__"]
lay = type(base)(base.protocol, base.train[keep], base.val[keep], base.test[keep],
                 {c: v[keep] for c, v in base.iid_clients.items()}, base.row_order, base.hashes)
cont, cat = R.types_for(full, lay.train, feats)
disc = BudgetDisc(lay, cont, cat, full.target)
perf = {}
pr = cProfile.Profile()
t0 = time.perf_counter()
pr.enable()
res = fit_control(arm, lay, feats, cont, cat, full.target, None, disc, OPTS, perf, False)
pr.disable()
wall = time.perf_counter() - t0
s = io.StringIO()
pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(30)
s2 = io.StringIO()
pstats.Stats(pr, stream=s2).sort_stats("tottime").print_stats(20)
with open(out, "w") as fh:
    fh.write(json.dumps({"sample": full.dataset, "k": k, "arm": arm, "wall_seconds": wall,
                         "rule_count": res.meta.get("rule_count"), "perf": {a: b for a, b in perf.items() if not isinstance(b, list)}}) + "\n")
    fh.write("=== cumulative\n" + s.getvalue() + "\n=== tottime\n" + s2.getvalue())
print(json.dumps({"wall_seconds": wall, "rule_count": res.meta.get("rule_count")}))
