"""Small read-only backend tests on original source; portable popup on copied source."""
from pathlib import Path
import sys,os,json,io,contextlib,importlib.util,unittest,hashlib,subprocess
HERE=Path(__file__).resolve().parents[1];OUT=HERE/'federated_prism_sources'
ORIGINAL=Path('/home/xinwen/projects/federated_prism_project (2)')
WORK=HERE/'verification_work';os.environ['TMPDIR']=str(WORK);os.environ['MPLCONFIGDIR']=str(WORK/'matplotlib')
sys.dont_write_bytecode=True
sys.path.insert(0,str(ORIGINAL/'project'))
spec=importlib.util.spec_from_file_location('original_backend_tests',ORIGINAL/'project/tests/test_github_backend.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
names=['test_exact_vendored_source','test_tokens_preserve_more_than_ten_bins_without_qcut','test_direct_upstream_order_matches_adapter_and_unknowns','test_multiple_conditions_and_nominal_identity','test_single_class_and_no_rules_do_not_fabricate_true_rules','test_zero_rule_means_saved_as_null_with_explicit_status']
with (WORK/'backend_tests.log').open('w') as log:
    outcome=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.TestSuite(module.GitHubBackendTests(n) for n in names))
assert outcome.wasSuccessful()
from github_prism_adapter import GitHubPRISM
import github_prism_adapter,numpy as np,pandas as pd
from inference import predict
X=pd.DataFrame({'a':[1]*15+[2]*15,'b':[1,2,3]*10,'nominal':['x','y']*15});y=pd.Series(['B']*15+['A']*15)
m=GitHubPRISM().fit(X,y,{'a':3,'b':3})
z=GitHubPRISM(100,.75).fit(X,y,{'a':3,'b':3})
native=z.upstream.predict(z.encode(X));federal,matched,ids=predict(X,z.rules,'A')
assert set(native)=={'B'} and set(federal)=={'A'} and not matched.any() and (ids==-1).all()
observations=dict(adapter_file=github_prism_adapter.__file__,upstream_file=sys.modules[GitHubPRISM.__module__].PrismRules.__module__,upstream_module_file=sys.modules['third_party.prism_rules.prism_rules'].__file__,unit_tests=outcome.testsRun,default_parameters=m.details['parameters'],internal_bin_ranges=m.upstream.bin_ranges,default_case_rule_order=[r.label for r in m.rules],translated_rules=[dict(conditions=r.conditions,THEN=r.label,support=r.support) for r in m.rules],upstream_predict_dict=m.details['upstream_predict_dict'],token_mappings=m.token_mappings,metadata_fields=sorted(m.details),per_rule_metadata_fields=sorted(m.rule_details[0]),zero_rule_native_default=sorted(set(native)),zero_rule_federated_explicit_majority=sorted(set(federal)),native_default_difference_explanation='Native default tie uses first-appearance integer class coding; federated fallback is a supplied training majority with lexicographic label ties. Matched predictions preserve native first-match order; defaults are not interchangeable.',note='Executed against original local source; vendor is excluded from distributable package due to missing license. No full grid or real dataset used.')
(WORK/'backend_observations.json').write_text(json.dumps(observations,ensure_ascii=False,indent=2))
print('BACKEND_PASS',outcome.testsRun,flush=True)

sys.path.insert(0,str(OUT/'Custom_Conflict_Popup_v3'))
from simple_view import Presentation
from attribute_client_view import load_client_record,selected_counts
from local_accuracy_view import load as local_accuracy
folder=OUT/'examples/popup/train_80';os.chdir(folder)
view=Presentation('synthetic_demo',2,2);view.load(folder)
assert view.store.target_classes('synthetic_demo')==['A','B','C']
for label in ['A','B','C']:
    view.select('synthetic_demo',2,2,'target',label)
    assert view.store.get('synthetic_demo',2,2)['targets'][label]['n']==2
assert len(view.attributes['synthetic_demo',2,2,38])==2
client=load_client_record(folder,'synthetic_demo',2,2,38)
assert selected_counts(client,'synthetic_numeric')[0]==[6,6]
assert selected_counts(client,'synthetic_category',1)[0]==[4,2]
assert local_accuracy(folder,'synthetic_demo',2,2,38)['local_mean_accuracy']==.5
preview=WORK/'synthetic_popup.png'
subprocess.run([sys.executable,'-B',str(OUT/'examples/open_popup_demo.py'),'--preview',str(preview)],env=os.environ,check=True,capture_output=True)
native_gui={'status':'NOT_TESTED'}
try:
    import tkinter as tk
    root=tk.Tk();root.withdraw();root.update_idletasks();root.destroy()
    native_gui={'status':'TK_AVAILABLE','interactive_window_test':False}
except Exception as e:native_gui={'status':'UNAVAILABLE','reason':str(e),'interactive_window_test':False}
assert not (OUT/'project/third_party/prism_rules/prism_rules.py').exists()
manifest=json.loads((OUT/'manifest.json').read_text())
for r in manifest['files']:
    assert hashlib.sha256(Path(r['source_path']).read_bytes()).hexdigest()==r['sha256'],r['source_path']
    assert hashlib.sha256((OUT/r['package_path']).read_bytes()).hexdigest()==r['sha256']
(WORK/'validation.json').write_text(json.dumps(dict(status='PASS',backend_reference_tests=outcome.testsRun,popup_synthetic_three_classes=True,popup_global_client_attribute_counts=True,popup_local_accuracy=True,popup_preview=True,native_gui=native_gui,original_files_unchanged=True,source_copies_byte_identical=True,third_party_source_intentionally_not_distributed=True,packaged_github_backend_executable=False,no_full_grid=True),ensure_ascii=False,indent=2))
print('POPUP_PASS: isolated copies, three target classes, Attribute/client/local metrics, offline preview; source bytes unchanged.',flush=True)
