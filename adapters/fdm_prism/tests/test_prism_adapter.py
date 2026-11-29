from dataclasses import replace
import json
import numpy as np
import pandas as pd
import pytest
import fdm_prism
from federated_decision_making.api import FitRequest
from federated_decision_making.datasets import partition
from federated_decision_making.registry import load_algorithm, plugin_code_fingerprint
from federated_decision_making.runner import Case, _metrics
from federated_decision_making.batch import execute_batch, paired_comparison
from federated_prism.experiments import train_evaluate
from federated_prism.io import encode

MODES = ['CENTRALIZED', 'FED_IID', 'FED_A05', 'FED_A01']

def fixture_frame():
    n = 120
    return pd.DataFrame({'x': np.arange(n, dtype=float), 'z': np.arange(n)%7,
                         'category': ['A','B','C']*(n//3),
                         'target': ['yes' if i%4<2 else 'no' for i in range(n)]})

def request(mode='FED_IID', **options):
    train=fixture_frame().iloc[:90].copy()
    return FitRequest(train=train, clients=partition(train,'target',mode,11,3),
                      features=('x','z','category'),target='target',mode=mode,seed=11,
                      options={'bins':3,**options})

@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('method',['equal_width','histogram_equalization'])
def test_identical_native_content_with_same_partitions(mode,method):
    r=request(mode,method=method,categorical_columns=['z'])
    model=load_algorithm('prism').fit(r)
    data=fixture_frame();features=list(r.features);X=data[features].copy();X['z']=X['z'].astype(str);y=data.target
    indices={'train':list(range(90)),'test':list(range(90,120)),
             'clients':[[int(v) for v in client.x] for client in r.clients.values()]}
    native=train_evaluate(X,y,indices,bins=3,method=method,backend='custom',parameters={'min_coverage':1})
    output=model.predict(data.iloc[90:][features]);diag=model.diagnostics()
    assert output.labels==[p['predicted'] for p in native['predictions']]
    assert output.covered==[p['rule_matched'] for p in native['predictions']]
    assert diag['rules']==json.loads(encode(native['rules']))
    assert diag['preprocessing']==native['preprocessing']
    assert [e['native'] for e in diag['local_exports']]==[json.loads(encode(e['native'])) for e in native['local_exports']]
    assert diag['if_conflicts']['conflict_ratio']==native['metrics']['conflict_ratio']
    assert len(diag['local_exports'])==len(r.clients)
    transformed=model.prep.transform(X.iloc[90:])
    expected=[sorted({str(rule.label) for rule in model.rules if rule.matches(transformed.iloc[[i]])[0]}) for i in range(30)]
    assert output.candidates==expected
    metric=_metrics(y.iloc[90:].to_numpy(),output)
    assert metric['accuracy']==native['metrics']['accuracy']
    assert metric['balanced_accuracy']==native['metrics']['balanced_accuracy']
    assert metric['coverage']==native['metrics']['overall_test_coverage']
    assert metric['conflict']==native['metrics']['prediction_disagreement_ratio']

@pytest.mark.parametrize('changes,match',[
    ({'mode':'UNKNOWN'},'does not support'),
    ({'features':('x','target')},'target leakage'),
    ({'features':('absent',)},'missing required'),
    ({'options':{'selection_policy':'GLOBAL_STRENGTH'}},'Unsupported PRISM'),
    ({'options':{'bins':True}},'bins'),
    ({'options':{'min_coverage':0}},'MIN_COVERAGE'),
    ({'options':{'categorical_columns':['absent']}},'categorical_columns'),
    ({'options':{'categorical_columns':'z'}},'categorical_columns'),
])
def test_invalid_contracts(changes,match):
    with pytest.raises(ValueError,match=match):load_algorithm('prism').fit(replace(request(),**changes))

def test_missing_and_invalid_client_membership():
    r=request();bad=r.train.copy();bad.loc[0,'x']=np.nan
    with pytest.raises(ValueError,match='missing values'):load_algorithm('prism').fit(replace(r,train=bad))
    clients={k:v.copy() for k,v in r.clients.items()};first=next(iter(clients));clients[first].loc[0,'x']=-999
    with pytest.raises(ValueError,match='partition the training rows'):load_algorithm('prism').fit(replace(r,clients=clients))
    with pytest.raises(ValueError,match='at least two'):load_algorithm('prism').fit(replace(r,clients={'fake':r.train}))

def test_no_inference_leakage_and_training_only_transform():
    r=request();model=load_algorithm('prism').fit(r);before=model.diagnostics()
    test=fixture_frame().iloc[90:][list(r.features)].copy();test['x']=1e9
    model.predict(test)
    assert model.diagnostics()==before
    with pytest.raises(ValueError,match='exactly'):model.predict(test.assign(target='secret'))
    with pytest.raises(ValueError,match='exactly'):model.predict(test.drop(columns=['z']))
    test.loc[test.index[0],'x']=np.nan
    with pytest.raises(ValueError,match='missing'):model.predict(test)

@pytest.mark.parametrize('single_class',[False,True])
def test_true_rules_or_no_rule_fallback(single_class):
    train=pd.DataFrame({'x':['same']*6,'target':['yes']*6 if single_class else ['yes','no']*3})
    r=FitRequest(train,{'central':train},('x',),'target','CENTRALIZED',1)
    m=load_algorithm('prism').fit(r);p=m.predict(pd.DataFrame({'x':['same','unseen']}))
    assert p.labels==(['yes','yes'] if single_class else ['no','no'])
    assert p.covered==([True,True] if single_class else [False,False])
    assert p.candidates==([['yes'],['yes']] if single_class else [[],[]])

def test_dependency_drift_fails_before_checkpoint_identity(monkeypatch):
    monkeypatch.setattr(fdm_prism,'EXPECTED_SOURCE_SHA256','0'*64)
    with pytest.raises(RuntimeError,match='fingerprint changed'):plugin_code_fingerprint('prism')

def test_nonfinite_numeric_values_rejected():
    r=request();bad=r.train.copy();bad['x']=np.inf
    clients=partition(bad,'target','FED_IID',11,3)
    with pytest.raises(ValueError,match='non-finite'):load_algorithm('prism').fit(replace(r,train=bad,clients=clients))

@pytest.mark.parametrize('mode',MODES)
def test_batch_resume_and_paired_majority(tmp_path,mode):
    f=tmp_path/'synthetic.csv';fixture_frame().to_csv(f,index=False)
    cases=[Case('adapter_synthetic',str(f),'target',('x','z','category'),algorithm=a,scenario=mode,seed=11,
                options={'bins':3} if a=='prism' else {}) for a in ['prism','majority']]
    output=tmp_path/'receipts';first=execute_batch(cases,output);assert first['successful']==2 and first['failed']==0
    mtimes={p.name:p.stat().st_mtime_ns for p in output.glob('*.json') if p.name!='BATCH_SUMMARY.json'}
    second=execute_batch(cases,output);assert second['skipped_verified']==2 and second['successful']==0
    assert {p.name:p.stat().st_mtime_ns for p in output.glob('*.json') if p.name!='BATCH_SUMMARY.json'}==mtimes
    paired=paired_comparison(output,'majority');assert len(paired)==1
    assert paired.iloc[0]['algorithm']=='prism'
    # Refit with the same contract must yield JSON-stable scientific diagnostics.
    a=load_algorithm('prism').fit(request(mode));b=load_algorithm('prism').fit(request(mode))
    assert a.diagnostics()==b.diagnostics()
