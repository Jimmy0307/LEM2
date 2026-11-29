"""Read-only comparison against the two archived CTG representative models."""
import argparse
import gzip
import json
from pathlib import Path
from federated_prism.experiments import ROOT, expand_config, run_task
from federated_prism.io import encode


def load(path):
    if path.suffix == '.gz':
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            return json.load(stream)
    return json.loads(path.read_text())


def verify(bundle):
    import csv
    config = json.loads((ROOT/'experiments/configs/workstation_check.json').read_text())
    config['datasets'][0]['csv_path'] = str(bundle/'data/cardiotocography/clean.csv')
    config['partition_path'] = str(bundle/'partitions/cardiotocography/train_80/c10_seed38.json')
    checks = []
    for task in expand_config(config):
        result = run_task(task, config['output_dir'])
        new = Path(result['result_dir'])
        parent = bundle/'models/cardiotocography/train_80'/task['method']/'c10_k7_seed38'
        candidates = sorted(parent.glob('attempt_*/completion.json'))
        good = [p for p in candidates if load(p).get('status') == 'SUCCESS']
        if not good:
            raise ValueError(f'No archived successful model: {parent}')
        old = good[-1].parent
        # Verify every original artifact before treating it as a baseline.
        import hashlib
        for name, sha in load(old/'completion.json')['artifacts'].items():
            if hashlib.sha256((old/name).read_bytes()).hexdigest() != sha:
                raise ValueError(f'Corrupt baseline: {old/name}')
        locals_old, locals_new = load(old/'local_rules.json.gz'), load(new/'local_exports.json')
        for before, after in zip(locals_old, locals_new):
            assert before['client_id'] == after['client_id']
            expected = [{'conditions': r['conditions'], 'label': r['class'],
                         'support': r['remaining_local_support']} for r in before['rules']]
            assert encode(expected) == encode(after['native']), 'local content/order/support'
        assert len(locals_old) == len(locals_new)
        diagnostics = load(old/'clients.json.gz')
        for before, after in zip(diagnostics, locals_new):
            for key in ('unresolved', 'stop_reasons', 'candidate_statistics'):
                assert encode(before[key]) == encode(after['metadata'][key]), key
        # Check every transformed row against the original frozen mapping, including test outliers.
        import numpy as np
        from federated_prism.datasets import load_dataset
        from federated_prism.preprocessing import SharedPreprocessor
        X, y, _ = load_dataset('cardiotocography', None,
            csv_path=task['dataset']['csv_path'], target_column=task['dataset']['target_column'])
        X['Tendency'] = X['Tendency'].astype(str)
        indices = load(new/'partition.json')
        prep = SharedPreprocessor(task['bins'], task['method']).fit([X.iloc[p] for p in indices['clients']])
        transformed = prep.transform(X)
        mapping_folder = bundle/'mappings/cardiotocography/train_80'/f"{task['method']}_k7_seed38"
        mapping = load(mapping_folder/'mapping.json')
        codes = np.load(mapping_folder/'codes.npy')
        for j, column in enumerate(mapping['features']):
            expected = (np.asarray(mapping['nominal_categories'][column], dtype=object)[codes[:,j]]
                        if column in mapping['nominal_categories'] else codes[:,j])
            assert transformed[column].tolist() == expected.tolist(), f'transform {column}'
        oldrules, newrules = load(old/'rules.json.gz'), load(new/'rules.json')
        assert encode([{'conditions':r['conditions'],'label':r['class'],'support':r['remaining_local_support']} for r in oldrules]) == encode([
            {k:r[k] for k in ('conditions','label','support')} for r in newrules]), 'global content/order/support'
        sources = load(old/'rule_sources.json.gz')
        assert [[(s['client_id'],s['local_rule_id']) for s in row['sources']] for row in sources] == [
            [(s['client_id'],s['local_rule_id']) for s in row['sources']] for row in newrules], 'sources'
        def csvrows(path):
            with path.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))
        assert csvrows(old/'predictions.csv') == csvrows(new/'predictions.csv'), 'per-row predictions'
        assert csvrows(old/'target_coverage.csv') == csvrows(new/'target_coverage.csv'), 'target coverage'
        metrics = load(old/'model.json')
        for key in ('accuracy','balanced_accuracy','overall_test_coverage','conflict_groups','full_IF_groups',
                    'shared_IF_groups','conflict_ratio','shared_IF_conflict_ratio','global_fallback','confusion_matrix'):
            assert metrics[key] == result[key], key
        oldlocal = load(old/'local_accuracy.json.gz')['local_metrics']
        newlocal = load(new/'local_metrics.json')
        assert [{k:v[k] for k in ('client_id','local_accuracy','fallback_rows','fallback_class','test_rows')} for v in oldlocal] == [
            {k:v[k] for k in ('client_id','local_accuracy','fallback_rows','fallback_class','test_rows')} for v in newlocal], 'shared-test local accuracy'
        checks.append({'method':task['method'], 'status':'PASS', 'backend':'custom', 'clients':10, 'bins':7, 'seed':38,
                       'train_rows':sum(result['client_sizes']), 'test_rows':result['overall_test_rows'],
                       'local_rules':result['local_rules_total'], 'global_rules':result['global_rules'],
                       'accuracy':result['accuracy'], 'overall_coverage':result['overall_test_coverage'],
                       'conflict_groups':result['conflict_groups'],
                       'exact':['all-row preprocessing codes','local diagnostics','local rules/order/support','global rules/order/support','client/local-rule sources',
                                'per-row predictions/matched/first rule ID','target coverage',
                                'classification/coverage/conflict metrics','shared-test local accuracy/fallback']})
    return checks

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bundle',type=Path,default=Path('/home/lung/prism_runs/he_20261119_141959'))
    args = parser.parse_args()
    print(json.dumps(verify(args.bundle),indent=2))
