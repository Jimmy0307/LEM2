"""Candidate support uses residual conjunction positives, without post-filtering."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from config import Config
from prism import PRISM
from grid_experiment import run_grid, summarize_runs


class MinCoverageTests(unittest.TestCase):
    def test_requires_positive_integer(self):
        for value in [0, -1, True, 1.5, '10']:
            for factory in [Config, PRISM]:
                with self.subTest(value=value, factory=factory), self.assertRaisesRegex(ValueError, 'positive integer'):
                    factory(min_coverage=value)

    def test_remaining_positives_are_used_after_previous_rule(self):
        # b=2 originally has ten A positives, but only five remain after a=1.
        X = pd.DataFrame({'a': np.repeat([1, 1, 0, 0, 0], 5),
                          'b': np.repeat([0, 2, 2, 1, 1], 5)})
        y = pd.Series(np.repeat(['A', 'A', 'A', 'B', 'B'], 5))
        baseline = PRISM(1).fit(X, y)
        self.assertEqual(sum(r.support for r in baseline.rules if r.label == 'A'), 15)
        limited = PRISM(10).fit(X, y)
        self.assertEqual([(r.conditions, r.label, r.support) for r in limited.rules],
                         [((('a', 1),), 'A', 10), ((('b', 1),), 'B', 10)])
        self.assertEqual(limited.unresolved, {'A': 5})
        self.assertEqual(limited.stop_reasons['A']['reason'], 'insufficient_positive_support')
        self.assertEqual(limited.stop_reasons['A']['max_candidate_positive_support'], 5)
        self.assertGreater(limited.candidate_statistics['A']['rejected_below_min_coverage'], 0)

    def test_conjunction_and_positive_count_not_total_support(self):
        # b=0 has ten A in full data, five within a=0; its total count is >=10.
        rows = [(0, 0, 'A')] * 5 + [(0, 1, 'A')] * 5 + [(0, 2, 'B')]
        rows += [(1, 0, 'A')] * 5 + [(1, 0, 'B')] * 10
        data = pd.DataFrame(rows, columns=['a', 'b', 'class'])
        model = PRISM(10).fit(data[['a', 'b']], data['class'])
        self.assertEqual(model.stop_reasons['A']['partial_conditions'], [('a', 0)])
        self.assertEqual(model.stop_reasons['A']['max_candidate_positive_support'], 5)
        self.assertEqual(model.stop_reasons['A']['reason'], 'insufficient_positive_support')
        self.assertEqual(model.stop_reasons['B']['reason'], 'cannot_form_pure_rule')
        self.assertEqual(model.rules, [])

    def test_multicondition_pure_rules_and_contradictory_stop(self):
        X = pd.DataFrame({'a': np.repeat([0, 0, 1, 1], 10),
                          'b': np.repeat([0, 1, 0, 1], 10)})
        y = pd.Series(np.repeat(['A', 'B', 'B', 'A'], 10))
        model = PRISM(10).fit(X, y)
        self.assertEqual(len(model.rules), 4)
        self.assertFalse(model.unresolved)
        for rule in model.rules:
            self.assertEqual(len(rule.conditions), 2)
            self.assertGreaterEqual(rule.support, 10)
            self.assertTrue((y[rule.matches(X)] == rule.label).all())
        model = PRISM(10).fit(pd.DataFrame({'a': [0] * 20}), pd.Series(['A'] * 10 + ['B'] * 10))
        self.assertEqual(model.rules, [])
        self.assertEqual({v['reason'] for v in model.stop_reasons.values()}, {'cannot_form_pure_rule'})

    def test_single_class_true_rule_is_preserved_not_postfiltered(self):
        model = PRISM(10).fit(pd.DataFrame({'a': [0, 1]}), pd.Series(['A', 'A']))
        self.assertEqual([(r.conditions, r.support) for r in model.rules], [((), 2)])
        self.assertEqual(model.candidate_statistics['A']['evaluated'], 0)
        self.assertFalse(model.unresolved)

    def test_grid_threshold_recorded_and_resume_cannot_mix(self):
        with tempfile.TemporaryDirectory(prefix='prism-mincov-') as temp:
            root = Path(temp)
            csv = root / 'input.csv'
            csv.write_text('a,label\n' + ''.join(f'{i%2},{"A" if i%2 else "B"}\n' for i in range(80)))
            specs = [dict(name='support-study', csv_path=csv, target_column='label', drop_columns=())]
            out = root / 'grid_mincov10'
            with contextlib.redirect_stdout(io.StringIO()):
                run_grid(specs, [2], [2], [38, 42], output_dir=out, min_coverage=10, make_plots=False)
            manifest = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(manifest['semantic']['min_coverage'], 10)
            frame = pd.read_csv(out / 'tables/runs_global.csv')
            self.assertEqual(frame.min_coverage.tolist(), [10, 10])
            self.assertIn('global_accuracy', frame)
            summary = pd.read_csv(out / 'tables/summary_by_dataset.csv').iloc[0]
            for source, mean_name, sd_name in [
                    ('global_accuracy', 'mean_accuracy', 'accuracy_sample_sd'),
                    ('global_coverage', 'mean_coverage', 'coverage_sample_sd'),
                    ('number_of_rules', 'mean_rule_count', 'rule_count_sample_sd')]:
                self.assertAlmostEqual(summary[mean_name], frame[source].mean())
                self.assertAlmostEqual(summary[sd_name], frame[source].std(ddof=1))
            self.assertTrue((out / 'runs/support-study/c2_k2_seed38_custom_mincov10/metrics.json').is_file())
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, 'Resume rejected'):
                run_grid(specs, [2], [2], [38, 42], output_dir=out, min_coverage=1, resume=True)
            frame.loc[0, 'min_coverage'] = 1
            with self.assertRaisesRegex(ValueError, 'cannot mix'):
                summarize_runs(frame, ['support-study'], [2], [2], [38, 42])


if __name__ == '__main__':
    unittest.main()
