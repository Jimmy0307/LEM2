import copy
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from federated_prism.algorithms import make_backend
from federated_prism.algorithms.base import RuleExport
from federated_prism.algorithms.custom_core import Rule
from federated_prism.algorithms.github import GitHubBackendUnavailable
from federated_prism.aggregation import aggregate, antecedent, conflict_metrics
from federated_prism.datasets import load_dataset
from federated_prism.evaluation import evaluate
from federated_prism.experiments import ROOT, expand_config, run_task, task_fingerprint, train_evaluate
from federated_prism.io import encode
from federated_prism.partitioning import split_data, validate_partition
from federated_prism.preprocessing import SharedPreprocessor
from visualization.popup import read_rows

class Regression(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT/"experiments/configs/smoke.json").read_text())
        self.X, self.y, _ = load_dataset("synthetic", None, csv_path=ROOT/"examples/synthetic.csv")

    def test_original_rules_order_diagnostics_and_per_row_predictions(self):
        fixture = json.loads((ROOT/"tests/fixtures/workstation_synthetic.json").read_text())
        _, _, indices = split_data(self.X, self.y, clients=2, test_size=1-.8, seed=38)
        self.assertEqual(indices, fixture["indices"])
        for method, expected in fixture["methods"].items():
            with self.subTest(method=method):
                actual = train_evaluate(self.X, self.y, indices, bins=3, method=method,
                                        backend="custom", parameters={"min_coverage": 1})
                self.assertEqual(encode([e["native"] for e in actual["local_exports"]]), encode(expected["local_rules"]))
                self.assertEqual(encode([{k:e["metadata"][k] for k in ("unresolved", "stop_reasons", "candidate_statistics")}
                                         for e in actual["local_exports"]]), encode(expected["diagnostics"]))
                self.assertEqual(encode([{k:r[k] for k in ("conditions", "label", "support")} for r in actual["rules"]]), encode(expected["global_rules"]))
                for key, old in [("predicted", "predictions"), ("rule_matched", "matched"), ("global_rule_id", "ids")]:
                    self.assertEqual([p[key] for p in actual["predictions"]], expected[old])

    def test_conflict_and_disagreement_have_distinct_denominators(self):
        rules = [Rule((("x", 1),), "A", 2), Rule((("x", 1),), "B", 3), Rule((("z", 1),), "B", 4)]
        exports = [RuleExport((rule,), [{"support":rule.support}], {"preprocessing":{"fingerprint":"v1"}}) for rule in rules]
        union, records = aggregate(exports, "v1")
        stats, _ = conflict_metrics(union, records, "v1")
        self.assertEqual((stats["conflict_groups"], stats["full_IF_groups"], stats["conflict_ratio"]), (1, 2, .5))
        X = pd.DataFrame({"x":[1,0,0], "z":[1,1,0]})
        metrics, target = evaluate(X, ["A","B","A"], rules, ["A","B","A"], ["A","B","C"])
        self.assertEqual(metrics["prediction_disagreement_rows"], 1)
        self.assertEqual(metrics["prediction_disagreement_ratio"], 1/3)
        self.assertEqual(metrics["overall_test_coverage"], 2/3)
        self.assertEqual(target[0]["target_test_coverage"], .5)
        self.assertIsNone(target[2]["target_test_coverage"])
        # Same THEN counts as target coverage even if an earlier other rule wins.
        self.assertEqual(target[1]["target_test_coverage"], 1)
        with self.assertWarns(UserWarning):
            _, extra = evaluate(X.iloc[:1], ["B"], rules, ["A"], ["A","B"])
        self.assertEqual(extra[1]["target_test_coverage"], 1)
        empty, _ = evaluate(X,["A","B","A"],[],["A","A","A"],["A","B"])
        self.assertEqual(empty["overall_test_coverage"],0)
        empty_stats, _ = conflict_metrics([],[],"v1")
        self.assertIsNone(empty_stats["conflict_ratio"])

    def test_union_preserves_all_source_support_and_first_rule(self):
        a, b = Rule((("x",1),("z",2)), "A", 3), Rule((("z",2),("x",1)), "A", 7)
        exports = [RuleExport((q,), [{"support":q.support}], {"preprocessing":{"fingerprint":"v1"}}) for q in [a,b]]
        rules, records = aggregate(exports, "v1")
        self.assertEqual(rules, [a])
        self.assertEqual([s["support"] for s in records[0]["sources"]], [3,7])
        self.assertEqual([(s["client_id"],s["local_rule_id"]) for s in records[0]["sources"]], [(0,0),(1,0)])
        self.assertNotEqual(antecedent(a,"v1"), antecedent(a,"v2"))
        self.assertNotEqual(antecedent(Rule((("x",1.),),"A"),"v1"), antecedent(Rule((("x",1),),"A"),"v1"))
        self.assertNotEqual(antecedent(Rule((("x",1.),),"A"),"v1"),
                            antecedent(Rule((("x",1.+1e-12),),"A"),"v1"))
        with self.assertRaises(ValueError):
            aggregate(exports, "different boundaries")

    def test_heldout_extrema_do_not_change_fit(self):
        train = pd.DataFrame({"x":[0.,1.,2.,3.],"constant":[4.,4.,4.,4.]})
        for method in ["equal_width","histogram_equalization"]:
            p = SharedPreprocessor(3,method).fit([train.iloc[:2],train.iloc[2:]])
            state = copy.deepcopy(p.metadata)
            out = p.transform(pd.DataFrame({"x":[-1e8,1e8],"constant":[-100.,100.]}))
            self.assertEqual(p.metadata,state)
            self.assertEqual(out.x.tolist(),[1,3])
            self.assertEqual(out.constant.tolist(),[1,1])

    def test_resume_fingerprints_and_corrupt_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            task = expand_config(self.config)[0]
            first = run_task(task, temporary)
            self.assertTrue(run_task(task, temporary)["cache_reused"])
            for key, value in (("bins",4),("seed",39),("backend","github"),
                               ("method","histogram_equalization"),("train_fraction",.6),("clients",3)):
                changed = copy.deepcopy(task); changed[key] = value
                self.assertNotEqual(task_fingerprint(task),task_fingerprint(changed),key)
            changed = copy.deepcopy(task); changed["parameters"] = {"min_coverage":2}
            self.assertNotEqual(task_fingerprint(task),task_fingerprint(changed))
            csv = Path(temporary)/"copy.csv"
            csv.write_bytes((ROOT/"examples/synthetic.csv").read_bytes())
            changed = copy.deepcopy(task); changed["dataset"]["csv_path"] = str(csv)
            before = task_fingerprint(changed)
            csv.write_text(csv.read_text().replace("0,0,A", "1,0,A",1))
            self.assertNotEqual(before,task_fingerprint(changed))
            artifact = Path(first["result_dir"])/"predictions.csv"
            artifact.write_text("corrupt")
            self.assertFalse(run_task(task, temporary)["cache_reused"])

    def test_github_is_explicitly_unavailable(self):
        with self.assertRaises(GitHubBackendUnavailable):
            make_backend("github")

    def test_partition_clients_and_gui_data(self):
        _,_,ix = split_data(self.X,self.y,clients=10,seed=38)
        validate_partition(ix,len(self.X),10)
        self.assertEqual(len(ix["clients"]),10)
        bad=copy.deepcopy(ix);bad["clients"][0].append(bad["test"][0])
        with self.assertRaises(ValueError):validate_partition(bad,len(self.X),10)
        columns,rows=read_rows("examples/summary.csv")
        self.assertTrue(columns and rows)

if __name__ == "__main__":
    unittest.main()
