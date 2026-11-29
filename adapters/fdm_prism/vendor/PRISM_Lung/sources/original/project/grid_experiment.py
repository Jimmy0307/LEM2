"""PRISM grid orchestration with evidence, exact-grid summaries and checked resume."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from importlib import metadata
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib
import json
import platform
import shutil

import numpy as np
import pandas as pd
from config import Config
from datasets import load_dataset
from main import run
from backends import backend_information, backend_tag

PROJECT = Path(__file__).resolve().parent
PIPELINE_FILES = ('datasets.py', 'config.py', 'main.py', 'splitter.py', 'client.py',
                  'server.py', 'discretizer.py', 'prism.py', 'aggregator.py',
                  'inference.py', 'metrics.py', 'grid_experiment.py', 'plotting.py',
                  'run_paper_grid.py', 'requirements.txt', 'backends.py', 'github_prism_adapter.py',
                  'third_party/prism_rules/prism_rules.py', 'third_party/prism_rules/SOURCE.json',
                  'third_party/prism_rules/NOTICE.md', 'third_party/prism_rules/UPSTREAM_README.md')
RUN_FILES = ('metrics.json', 'bins.json', 'rules.json', 'rules.txt',
             'rule_sources.json', 'predictions.csv', 'local_rules.json', 'local_predictions.csv', 'backend_details.json')
PAPER_DATASETS = {'breast_cancer', 'cleveland', 'ckd', 'parkinsons', 'pima'}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes():
    return {name: sha256(PROJECT / name) for name in PIPELINE_FILES}


def environment():
    """Record all installed package versions, including plotting dependencies."""
    return {'python': platform.python_version(), 'packages': {
        dist.metadata['Name']: dist.version for dist in metadata.distributions()}}


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


def validate_grid(specs, clients, bins, seeds, test_size, stratify, workers):
    """Validate explicit inputs through the authoritative loader, without adapters."""
    if not specs or len({s['name'] for s in specs}) != len(specs):
        raise ValueError('Dataset names must be nonempty and unique')
    for spec in specs:
        name = spec['name']
        if not isinstance(name, str) or not name or name in ('.', '..') or '/' in name or '\\' in name:
            raise ValueError('Dataset names must be simple directory names')
    for values, label in ((clients, 'clients'), (bins, 'bins'), (seeds, 'seeds')):
        if not values or len(values) != len(set(values)):
            raise ValueError(f'{label} must be nonempty and distinct')
        if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
            raise ValueError(f'{label} must contain integers')
    if any(c not in (2, 3, 4, 5) for c in clients):
        raise ValueError('Client values must be in 2..5')
    if any(k < 2 for k in bins):
        raise ValueError('Bins must be >= 2')
    if any(s < 0 or s >= 2**32 for s in seeds):
        raise ValueError('Seeds must be in 0..2**32-1')
    if not 0 < test_size < 1 or not isinstance(stratify, bool):
        raise ValueError('Invalid test_size or stratify')
    if not isinstance(workers, int) or isinstance(workers, bool) or workers < 1:
        raise ValueError('WORKERS must be a positive integer')
    data = []
    for spec in specs:
        X, y, info = load_dataset(spec['name'], PROJECT / 'data', spec['csv_path'],
                                 spec['target_column'], spec['drop_columns'])
        info = dict(info)
        info.update({'dataset': spec['name'], 'original_rows': info['rows'] + info['dropped_missing'],
                     'class_counts': y.value_counts().to_dict(),
                     'feature_types': X.dtypes.astype(str).to_dict(),
                     'cleaned_data_sha256': hashlib.sha256(
                         pd.util.hash_pandas_object(pd.concat([X, y], axis=1), index=True).values.tobytes()
                     ).hexdigest()})
        data.append(info)
    return data


def flatten_result(result):
    cfg = result['config']
    base = {key: cfg[key] for key in ('dataset', 'clients', 'bins', 'seed', 'min_coverage', 'prism_backend', 'github_min_coverage', 'github_min_prob')}
    base.update(source_commit=result['backend']['source'].get('commit'),
                source_sha256=result['backend']['source'].get('source_sha256', result['backend']['source'].get('sha256')))
    global_row = {**base, 'global_balanced_accuracy': result['balanced_accuracy'],
        'global_accuracy': result['accuracy'], 'labels': json.dumps(result['labels']),
        'confusion_matrix': json.dumps(result['confusion_matrix']),
        'global_coverage': result['coverage'], 'number_of_rules': result['number_of_rules'],
        'mean_conditions_per_rule': result['mean_conditions_per_rule'],
        'mean_conditions_status': result['mean_conditions_status'],
        'local_mean_balanced_accuracy': result['local_mean_balanced_accuracy'],
        'global_minus_local_mean': result['global_minus_local_mean'],
        'training_rows': sum(result['client_sizes']), 'test_rows': len(result['split_indices']['test']),
        'retained_rows': result['provenance']['rows'], 'features': result['provenance']['features'],
        'majority_class': result['majority_class'], 'duration_seconds': result['duration_seconds']}
    local_rows = [{**base, **{key: item[key] for key in
        ('client_id', 'training_rows', 'balanced_accuracy', 'accuracy', 'coverage', 'number_of_rules', 'majority_class', 'labels', 'confusion_matrix', 'mean_conditions_per_rule', 'mean_conditions_status')}}
        for item in result['local_evaluation']]
    return global_row, local_rows


def execute_job(payload):
    """Resume only a signed completion whose saved artifacts all match their hashes."""
    cfg, signature, expected_csv_hash = payload
    output = cfg.output_dir
    completion = output / 'completion.json'
    cached = False
    if completion.is_file():
        try:
            marker = json.loads(completion.read_text())
            if marker['signature'] != signature:
                raise ValueError(f'Run signature mismatch: {output}')
            if set(marker['files']) == set(RUN_FILES) and all(
                    (output / name).is_file() and sha256(output / name) == marker['files'][name]
                    for name in RUN_FILES):
                result = json.loads((output / 'metrics.json').read_text())
                cfg_saved = result['config']
                cached = all(cfg_saved[key] == value for key, value in {
                    'dataset': cfg.dataset, 'clients': cfg.clients, 'bins': cfg.bins,
                    'seed': cfg.seed, 'test_size': cfg.test_size, 'stratify': cfg.stratify,
                    'min_coverage': cfg.min_coverage, 'prism_backend': cfg.prism_backend,
                    'github_min_coverage': cfg.github_min_coverage, 'github_min_prob': cfg.github_min_prob,
                    'target_column': cfg.target_column, 'drop_columns': list(cfg.drop_columns)
                }.items()) and result['provenance']['sha256'] == expected_csv_hash
        except (KeyError, json.JSONDecodeError, OSError):
            cached = False
    if not cached:
        result = run(cfg, verbose=False)
        if result['provenance']['sha256'] != expected_csv_hash:
            raise ValueError(f'CSV changed during experiment: {cfg.csv_path}')
        atomic_json(completion, {'signature': signature,
                                 'files': {name: sha256(output / name) for name in RUN_FILES}})
    return result, cached


def summarize_runs(frame, dataset_names, clients, bins, seeds):
    """Equal weight per dataset/seed. Reject missing, unexpected or duplicated jobs.

    sample_sd in per_dataset is over seeds only. In combined it is over all
    dataset x seed scores for a fixed C/k. Both use ddof=1; a singleton has NaN SD.
    """
    if 'min_coverage' in frame and (frame.min_coverage.isna().any() or frame.min_coverage.nunique() != 1):
        raise ValueError('Summary cannot mix MIN_COVERAGE settings')
    for field in ('prism_backend', 'github_min_coverage', 'github_min_prob', 'source_sha256'):
        if field in frame and frame[field].nunique(dropna=False) != 1:
            raise ValueError(f'Summary cannot mix backend configurations: {field}')
    keys = ['dataset', 'clients', 'bins', 'seed']
    expected = {(d, c, k, s) for d in dataset_names for c in clients for k in bins for s in seeds}
    actual = set(frame[keys].itertuples(index=False, name=None))
    if frame.duplicated(keys).any() or actual != expected or len(frame) != len(expected):
        raise ValueError('Summary requires a complete, non-duplicated requested grid')
    for field in ('global_balanced_accuracy', 'local_mean_balanced_accuracy'):
        if not np.isfinite(frame[field]).all() or not frame[field].between(0, 1).all():
            raise ValueError(f'Invalid scores in {field}')
    agg = dict(mean_balanced_accuracy=('global_balanced_accuracy', 'mean'),
               sample_sd=('global_balanced_accuracy', lambda s: s.std(ddof=1)),
               local_mean_balanced_accuracy=('local_mean_balanced_accuracy', 'mean'),
               local_mean_sample_sd=('local_mean_balanced_accuracy', lambda s: s.std(ddof=1)),
               global_minus_local_mean=('global_minus_local_mean', 'mean'))
    agg.update(coverage_sample_sd=('global_coverage', lambda s: s.std(ddof=1)),
               rule_count_sample_sd=('number_of_rules', lambda s: s.std(ddof=1)))
    if 'global_accuracy' in frame:
        agg.update(mean_accuracy=('global_accuracy', 'mean'),
                   accuracy_sample_sd=('global_accuracy', lambda s: s.std(ddof=1)))
    if 'mean_conditions_per_rule' in frame:
        agg.update(mean_conditions_per_rule=('mean_conditions_per_rule', 'mean'),
                   conditions_sample_sd=('mean_conditions_per_rule', lambda s: s.std(ddof=1)),
                   n_defined_condition_means=('mean_conditions_per_rule', 'count'))
    per_dataset = frame.groupby(['dataset', 'clients', 'bins'], sort=False).agg(
        n_seeds=('global_balanced_accuracy', 'size'),
        mean_coverage=('global_coverage', 'mean'), mean_rule_count=('number_of_rules', 'mean'), **agg).reset_index()
    per_dataset['sd_scope'] = 'seeds within one dataset and C/k'
    combined = frame.groupby(['clients', 'bins'], sort=False).agg(
        n_scores=('global_balanced_accuracy', 'size'),
        mean_coverage=('global_coverage', 'mean'), mean_rule_count=('number_of_rules', 'mean'), **agg).reset_index()
    combined['n_datasets'] = len(dataset_names)
    combined['n_seeds'] = len(seeds)
    combined['sd_scope'] = 'all dataset x seed scores within C/k'
    if 'min_coverage' in frame:
        per_dataset['min_coverage'] = int(frame.min_coverage.iloc[0])
        combined['min_coverage'] = int(frame.min_coverage.iloc[0])
    for field in ('prism_backend', 'github_min_coverage', 'github_min_prob', 'source_commit', 'source_sha256'):
        if field in frame:
            per_dataset[field] = frame[field].iloc[0]
            combined[field] = frame[field].iloc[0]
    if 'mean_conditions_per_rule' in frame:
        for table in (per_dataset, combined):
            table['conditions_mean_scope'] = 'defined per-run means only; zero-rule runs excluded with count disclosed'
    return per_dataset, combined


def write_tables(frame, local_frame, names, clients, bins, seeds, output):
    per_dataset, combined = summarize_runs(frame, names, clients, bins, seeds)
    keys = ['dataset', 'clients', 'bins', 'seed']
    expected_local = {(d, c, k, s, i) for d in names for c in clients for k in bins
                      for s in seeds for i in range(c)}
    if local_frame.duplicated(keys + ['client_id']).any() or set(
            local_frame[keys + ['client_id']].itertuples(index=False, name=None)) != expected_local:
        raise ValueError('Local table requires every client in every requested experiment')
    local_mean = local_frame.groupby(keys)['balanced_accuracy'].mean()
    actual_mean = frame.set_index(keys)['local_mean_balanced_accuracy']
    if not np.allclose(local_mean.sort_index(), actual_mean.sort_index()):
        raise ValueError('Local mean is not the equal-weight client mean')
    wide = local_frame.pivot(index=keys, columns='client_id', values='balanced_accuracy')
    wide.columns = [f'client_{int(i)}_ba' for i in wide.columns]
    comparison = frame.merge(wide.reset_index(), on=keys)
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    frames = {'runs_global': frame.sort_values(keys), 'runs_local': local_frame.sort_values(keys + ['client_id']),
              'local_global_comparison': comparison.sort_values(keys),
              'summary_by_dataset': per_dataset, 'summary_all_datasets': combined}
    for filename, table in frames.items():
        table.to_csv(output / f'{filename}.csv', index=False, float_format='%.12f')
    combined.pivot(index='clients', columns='bins', values='mean_balanced_accuracy').reindex(
        index=clients, columns=bins).to_csv(output / 'fig1_global_matrix.csv', float_format='%.12f')
    return per_dataset, combined


def run_grid(specs, client_values, bin_values, seeds, test_size=.20, stratify=False,
             workers=1, output_dir=None, make_plots=True, resume=False, min_coverage=1,
             prism_backend='custom', github_min_coverage=10, github_min_prob=.75):
    """Execute a new selected grid; explicitly checked resume is optional.

    A selected subset can have its own completed figures with disclosed counts.
    An unfinished selected Cartesian product never gets summaries or figures.
    """
    backend_config = Config(min_coverage=min_coverage, prism_backend=prism_backend,
                            github_min_coverage=github_min_coverage, github_min_prob=github_min_prob)
    backend = backend_information(backend_config)
    tag = backend_tag(backend_config)
    if output_dir is None:
        if resume:
            raise ValueError('Resume requires an explicit previous OUTPUT_DIR')
        stamp = datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y%m%d_%H%M%S_%f')
        output = PROJECT / 'results' / f'paper_grid_{tag}_{stamp}'
    else:
        output = Path(output_dir).expanduser()
        if not output.is_absolute(): output = PROJECT / output
    output = output.resolve()
    print(f'Full output path: {output}', flush=True)
    if output.exists() and not resume:
        raise FileExistsError(f'Output already exists; choose a new path or explicit checked resume: {output}')
    data = validate_grid(specs, client_values, bin_values, seeds, test_size, stratify, workers)
    clients, bins = sorted(client_values), sorted(bin_values)
    names = [s['name'] for s in specs]
    semantic = {'datasets': data, 'clients': clients, 'bins': bins, 'seeds': list(seeds),
                'test_size': test_size, 'stratify': stratify, 'min_coverage': min_coverage,
                'prism_backend': prism_backend, 'github_min_coverage': github_min_coverage,
                'github_min_prob': github_min_prob, 'backend': backend, 'source_hashes': source_hashes(),
                'environment': environment(), 'local_fallback': 'local training majority; lexicographic ties',
                'global_fallback': 'global training majority; lexicographic ties',
                'source_row': 'cleaned positional row after dropna/reset, not original CSV row'}
    signature = hashlib.sha256(json.dumps(semantic, sort_keys=True).encode()).hexdigest()
    manifest_path = output / 'manifest.json'
    if resume:
        if not manifest_path.is_file(): raise ValueError('Resume requires the previous grid manifest')
        previous = json.loads(manifest_path.read_text())
        if previous.get('signature') != signature:
            raise ValueError('Resume rejected: CSV, settings, code or package versions differ')
    else:
        output.mkdir(parents=True, exist_ok=False)
        snapshot = output / 'implementation'; snapshot.mkdir()
        for name in PIPELINE_FILES:
            destination = snapshot / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT / name, destination)
    full = (set(names) == PAPER_DATASETS and clients == [2, 3, 4, 5] and bins == [2, 3, 4, 5, 6, 7]
            and set(seeds) == {38, 39, 40, 41, 42} and test_size == .20 and stratify is False)
    manifest = {'signature': signature, 'semantic': semantic, 'status': 'running',
        'expected_runs': len(names) * len(clients) * len(bins) * len(seeds), 'completed_runs': 0,
        'full_requested_grid': full, 'selected_grid_complete': False,
        'paper_alignment': {'implementation': 'Current formal PRISM implementation; not exact numerical reproduction',
            'author_seeds': 'unknown; seeds 38..42 are selected by this project',
            'ckd_preprocessing': 'author preprocessing unknown; current complete-case CSV is retained',
            'other_algorithms': 'LEM2 and RIPPER not implemented or plotted'}}
    atomic_json(manifest_path, manifest)
    jobs = []
    for spec, info in zip(specs, data):
        print(f"{spec['name']}: {info['original_rows']} -> {info['rows']} rows; {info['features']} features", flush=True)
        for c in clients:
            for k in bins:
                for seed in seeds:
                    cfg = Config(dataset=spec['name'], csv_path=Path(info['source']),
                        target_column=spec['target_column'], drop_columns=tuple(spec['drop_columns']),
                        clients=c, bins=k, seed=seed, test_size=test_size, stratify=stratify, min_coverage=min_coverage, prism_backend=prism_backend,
                        github_min_coverage=github_min_coverage, github_min_prob=github_min_prob,
                        output_dir=output / 'runs' / spec['name'] / f'c{c}_k{k}_seed{seed}_{tag}')
                    jobs.append((cfg, signature, info['sha256']))
    print(f'Grid: {len(jobs)} PRISM runs; workers={workers}', flush=True)
    global_rows, local_rows = [], []
    splits, partitions = {}, {}

    def collect(value):
        result, cached = value
        row, locals_for_run = flatten_result(result)
        d, c, s = row['dataset'], row['clients'], row['seed']
        split = {key: result['split_indices'][key] for key in ('train', 'test')}
        parts = result['split_indices']['clients']
        if splits.setdefault((d, s), split) != split:
            raise ValueError('Train/test split differs across C/k for the same dataset/seed')
        if partitions.setdefault((d, c, s), parts) != parts:
            raise ValueError('Client allocation differs across k for the same dataset/C/seed')
        global_rows.append(row); local_rows.extend(locals_for_run)
        manifest['completed_runs'] = len(global_rows)
        atomic_json(manifest_path, manifest)
        print(f"[{len(global_rows):3d}/{len(jobs)}] {d} C={c} k={row['bins']} seed={s} "
              f"{tag} global BA={row['global_balanced_accuracy']:.4f} local mean BA={row['local_mean_balanced_accuracy']:.4f}"
              + (' [verified cache]' if cached else ''), flush=True)

    try:
        if workers == 1:
            for job in jobs: collect(execute_job(job))
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(execute_job, job) for job in jobs]
                for future in as_completed(futures): collect(future.result())
        if source_hashes() != semantic['source_hashes'] or environment() != semantic['environment']:
            raise ValueError('Code or packages changed during execution; no summaries will be produced')
        if any(sha256(info['source']) != info['sha256'] for info in data):
            raise ValueError('CSV changed during execution; no summaries will be produced')
        per_dataset, combined = write_tables(pd.DataFrame(global_rows), pd.DataFrame(local_rows),
                                             names, clients, bins, seeds, output / 'tables')
        if make_plots:
            from plotting import create_figures
            create_figures(per_dataset, combined, names, clients, bins, seeds,
                           output / 'figures', test_size, stratify, full, min_coverage=min_coverage,
                           prism_backend=prism_backend, github_min_coverage=github_min_coverage,
                           github_min_prob=github_min_prob)
        manifest.update(status='complete', selected_grid_complete=True,
                        split_consistency_verified=True, client_allocation_consistency_verified=True)
        atomic_json(manifest_path, manifest)
    except BaseException as error:
        manifest.update(status='failed_or_interrupted', error=str(error))
        atomic_json(manifest_path, manifest)
        raise
    print(f'Complete: {len(jobs)} runs. Tables: {output / "tables"}; figures: {output / "figures"}', flush=True)
    return output
