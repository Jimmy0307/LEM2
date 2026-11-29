"""Pinned upstream, reversible bins and shared federated inference evidence."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from config import Config
from github_prism_adapter import GitHubPRISM, PrismRules, source_information, SOURCE_SHA256
from inference import predict
from prism import PRISM
from main import run
from grid_experiment import run_grid, flatten_result, summarize_runs
import run_paper_grid


class GitHubBackendTests(unittest.TestCase):
    def simple(self):
        X=pd.DataFrame({'a':[1]*15+[2]*15,'b':[1,2,3]*10,'c':['x','y']*15})
        return X,pd.Series(['B']*15+['A']*15)

    def assert_predictions(self, model, X):
        pred,matched,ids=predict(X,model.rules,'fallback')
        if model.upstream is not None:
            upstream=model.upstream.predict(model.encode(X),leave_unknown=True)
            self.assertEqual(upstream[matched].tolist(),pred[matched].tolist())
            self.assertTrue((upstream[~matched]=='NO PREDICTION').all())
        self.assertTrue((pred[~matched]=='fallback').all())
        self.assertTrue((ids[~matched]==-1).all())

    def test_exact_vendored_source(self):
        info=source_information()
        self.assertEqual(info['source_sha256'],SOURCE_SHA256)
        self.assertEqual(info['modifications'],[])
        self.assertEqual(info['commit'],'43ba1c7e352118629b73ba41f17a286dc07e67e0')

    def test_tokens_preserve_more_than_ten_bins_without_qcut(self):
        # >10 unique numeric IDs would enter upstream qcut without tokenization.
        X=pd.DataFrame({'a':np.repeat(np.arange(1,13),12),
                        'b':np.tile(np.arange(1,13),12),'nominal':['x','y']*72})
        y=pd.Series(np.repeat(['A']*6+['B']*6,12))
        with patch('pandas.qcut',side_effect=AssertionError('second binning forbidden')) as qcut:
            model=GitHubPRISM(10,.75).fit(X,y,{'a':12,'b':12})
        qcut.assert_not_called()
        self.assertEqual(model.upstream.bin_ranges,{})
        encoded=model.encode(X)
        self.assertEqual(encoded.a.nunique(),12)
        self.assertEqual(encoded.b.nunique(),12)
        self.assertFalse(encoded.isna().any().any())
        for feature in ['a','b']:
            reverse={v['token']:v['value'] for v in model.token_mappings[feature]['values']}
            self.assertEqual(encoded[feature].map(reverse).tolist(),X[feature].tolist())
        self.assertEqual(encoded.nominal.tolist(),X.nominal.tolist())
        self.assert_predictions(model,X)

    def test_direct_upstream_order_matches_adapter_and_unknowns(self):
        X,y=self.simple()
        model=GitHubPRISM().fit(X,y,{'a':2,'b':3})
        raw=PrismRules(min_coverage=10,min_prob=.75)
        df=model.encode(X);df[model.target_column]=y
        with contextlib.redirect_stdout(io.StringIO()): raw.get_prism_rules(df,model.target_column)
        self.assertEqual(raw.predict_dict,model.upstream.predict_dict)
        # Class order is first appearance encoded upstream, not sorted string labels.
        self.assertEqual([r.label for r in model.rules],['B','A'])
        self.assertEqual([r.conditions for r in model.rules],[(('a',1),),(('a',2),)])
        extra=pd.DataFrame({'a':[1,2,3], 'b':[1,1,1], 'c':['x','y','unseen']})
        # Map includes all possible global bins, even when absent locally.
        model=GitHubPRISM().fit(X,y,{'a':3,'b':3})
        self.assert_predictions(model,extra)
        for rule,details in zip(model.rules,model.rule_details):
            self.assertEqual(rule.support,details['residual_positive_support'])

    def test_multiple_conditions_and_nominal_identity(self):
        rows=[(a,b,z,'A' if a==b else 'B') for a in ['red','blue']
              for b in ['red','blue'] for z in ['u','v'] for _ in range(10)]
        df=pd.DataFrame(rows,columns=['a','b','z','label'])
        model=GitHubPRISM().fit(df.drop(columns='label'),df.label)
        self.assertTrue(any(len(r.conditions)>1 for r in model.rules))
        self.assert_predictions(model,df.drop(columns='label'))

    def test_single_class_and_no_rules_do_not_fabricate_true_rules(self):
        X,y=self.simple()
        # Source itself removes constant target then fails. Adapter records this.
        df=X.astype(str);df['label']='A'
        with self.assertRaises(KeyError), contextlib.redirect_stdout(io.StringIO()):
            PrismRules().get_prism_rules(df,'label')
        single=GitHubPRISM().fit(X,pd.Series(['A']*len(X)),{'a':2,'b':3})
        self.assertEqual(single.rules,[])
        self.assertEqual(single.details['training_status'],'skipped_single_class_target_would_be_dropped')
        self.assert_predictions(single,X)
        # Preserve source's strict outer >min_coverage and one-feature early break.
        for features,labels in [(X,y),(X[['a']],y)]:
            model=GitHubPRISM(100,.75).fit(features,labels,{'a':2,'b':3} if len(features.columns)>1 else {'a':2})
            self.assertEqual(model.rules,[])
            self.assert_predictions(model,features)
        one_feature=GitHubPRISM(1,.75).fit(X[['a']],y,{'a':2})
        self.assertEqual(one_feature.rules,[])  # Last available feature is not appended upstream.

    def test_impure_upstream_rules_and_conflicting_class_order_preserved(self):
        # Indistinguishable A/B rows, plus another group; probability threshold .5.
        X=pd.DataFrame({'a':[1]*30+[2]*30,'b':[1,2,3]*20,'c':['x','y']*30})
        y=pd.Series((['A','B']*15)+(['A']*24+['B']*6))
        model=GitHubPRISM(5,.5).fit(X,y,{'a':2,'b':3})
        self.assertTrue(any(d['residual_probability']<1 for d in model.rule_details))
        self.assert_predictions(model,X)
        # Explicit identical antecedent/opposite label from structured upstream output.
        raw=GitHubPRISM().fit(*self.simple(),numeric_bin_counts={'a':2,'b':3})
        raw.upstream.predict_dict={0:[ [('a','__global_bin_1__',1.,15)] ],
                                   1:[ [('a','__global_bin_1__',0.,0)] ]}
        raw.rules,raw.rule_details=[],[]
        raw._translate_rules(*self.simple())
        self.assertEqual(raw.rules[0].conditions,raw.rules[1].conditions)
        self.assertNotEqual(raw.rules[0].label,raw.rules[1].label)
        pred,matched,ids=predict(self.simple()[0],raw.rules,'fallback')
        self.assertTrue((ids[:15]==0).all())

    def test_custom_probability_is_not_changed_and_backend_validation(self):
        X,y=self.simple()
        self.assertEqual(type(PRISM()),PRISM)
        for settings in [dict(prism_backend='other'),dict(github_min_coverage=0),
                         dict(github_min_prob=0),dict(github_min_prob=float('nan'))]:
            with self.assertRaises(ValueError): Config(**settings)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);csv=root/'data.csv'
            df=X.copy();df['label']=y;df.to_csv(csv,index=False)
            first=run(Config(csv_path=csv,target_column='label',clients=2,prism_backend='custom',
                             github_min_prob=.1,output_dir=root/'a'),verbose=False)
            second=run(Config(csv_path=csv,target_column='label',clients=2,prism_backend='custom',
                              github_min_prob=1.,output_dir=root/'b'),verbose=False,
                       split_indices=first['split_indices'])
            self.assertEqual((root/'a/rules.json').read_bytes(),(root/'b/rules.json').read_bytes())
            self.assertEqual((root/'a/predictions.csv').read_bytes(),(root/'b/predictions.csv').read_bytes())
            self.assertEqual(first['backend']['active_parameters']['purity'],1.)

    def test_github_grid_launcher_parallel_and_resume_signature(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);csv=root/'data.csv';X,y=self.simple()
            df=pd.concat([X]*4,ignore_index=True);df['label']=pd.concat([y]*4,ignore_index=True);df.to_csv(csv,index=False)
            specs=[dict(name='check',csv_path=csv,target_column='label',drop_columns=())]
            settings=dict(DATASETS=[dict(name='check',CSV_PATH=csv,TARGET_COLUMN='label',DROP_COLUMNS=())],
                          CLIENT_VALUES=[2],BIN_VALUES=[3],SEEDS=[38,42],WORKERS=2,
                          OUTPUT_DIR=root/'github_grid',PRISM_BACKEND='github',RESUME=False)
            with patch.multiple(run_paper_grid,**settings),contextlib.redirect_stdout(io.StringIO()):
                out=run_paper_grid.main()
            self.assertTrue((out/'implementation/third_party/prism_rules/prism_rules.py').is_file())
            self.assertTrue((out/'figures/fig1_prism_global.png').is_file())
            self.assertIn('github min_cov=10',(out/'figures/fig1_prism_global.svg').read_text())
            frame=pd.read_csv(out/'tables/runs_global.csv')
            self.assertTrue((frame.prism_backend=='github').all())
            for change in [dict(prism_backend='custom'),dict(prism_backend='github',github_min_prob=.9),
                           dict(prism_backend='github',github_min_coverage=11)]:
                with contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(ValueError,'Resume rejected'):
                    run_grid(specs,[2],[3],[38,42],output_dir=out,resume=True,**change)
            with contextlib.redirect_stdout(io.StringIO()) as log:
                run_grid(specs,[2],[3],[38,42],output_dir=out,resume=True,prism_backend='github')
            self.assertEqual(log.getvalue().count('[verified cache]'),2)

    def test_heldout_changes_cannot_change_bins_or_local_rules(self):
        from dataclasses import replace
        from datasets import load_dataset
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);csv=root/'data.csv';X,y=self.simple()
            df=X.copy();df['label']=y;df.to_csv(csv,index=False)
            X,y,info=load_dataset('check',PROJECT/'data',csv,'label',())
            for backend in ['custom','github']:
                cfg=Config(csv_path=csv,target_column='label',clients=2,prism_backend=backend,
                           github_min_coverage=2,output_dir=root/(backend+'_before'))
                baseline=run(cfg,verbose=False)
                altered=X.copy()
                for name in altered.select_dtypes(include='number'):
                    altered.loc[baseline['split_indices']['test'],name]=10000000
                changed=root/(backend+'_after')
                with patch('main.load_dataset',return_value=(altered,y,info)):
                    second=run(replace(cfg,output_dir=changed),verbose=False,
                               split_indices=baseline['split_indices'])
                self.assertEqual((cfg.output_dir/'bins.json').read_bytes(),(changed/'bins.json').read_bytes())
                self.assertEqual((cfg.output_dir/'local_rules.json').read_bytes(),(changed/'local_rules.json').read_bytes())
                self.assertEqual(baseline['majority_class'],second['majority_class'])

    def test_zero_rule_means_saved_as_null_with_explicit_status(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);csv=root/'data.csv';X,y=self.simple()
            df=X.copy();df['label']=y;df.to_csv(csv,index=False)
            result=run(Config(csv_path=csv,target_column='label',clients=2,prism_backend='github',
                              github_min_coverage=100,output_dir=root/'zero'),verbose=False)
            self.assertEqual(result['number_of_rules'],0)
            self.assertIsNone(result['mean_conditions_per_rule'])
            self.assertEqual(result['mean_conditions_status'],'undefined_no_rules')
            self.assertEqual(result['coverage'],0.)
            self.assertTrue(all(v['mean_conditions_per_rule'] is None for v in result['local_evaluation']))
            row,_=flatten_result(result)
            per,combined=summarize_runs(pd.DataFrame([row]),[result['config']['dataset']],[2],[4],[42])
            self.assertTrue(pd.isna(per.iloc[0].mean_conditions_per_rule))
            self.assertEqual(per.iloc[0].n_defined_condition_means,0)
            bad={**result['split_indices'],'test':result['split_indices']['train'][:2]}
            with self.assertRaisesRegex(ValueError,'Saved split'):
                run(Config(csv_path=csv,target_column='label',clients=2,output_dir=root/'bad'),
                    verbose=False,split_indices=bad)


if __name__=='__main__': unittest.main()
