"""Backend selection, active parameter naming and source provenance."""
import hashlib
from pathlib import Path
from prism import PRISM


def backend_tag(config):
    if config.prism_backend == 'custom': return f'custom_mincov{config.min_coverage}'
    from github_prism_adapter import COMMIT
    probability = format(config.github_min_prob, '.12g').replace('.', 'p')
    return f'github_mincov{config.github_min_coverage}_minprob{probability}_src{COMMIT[:8]}'


def backend_information(config):
    if config.prism_backend == 'custom':
        source = Path(__file__).resolve().parent / 'prism.py'
        return {'name': 'custom', 'active_parameters': {'min_coverage': config.min_coverage,
            'purity': 1.0}, 'source': {'file': 'prism.py', 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()},
            'support_scope': 'target positives in remaining conjunction; pure rules only'}
    from github_prism_adapter import source_information
    return {'name': 'github', 'active_parameters': {'min_coverage': config.github_min_coverage,
        'min_prob': config.github_min_prob, 'nbins': 3, 'verbose': 0}, 'source': source_information(),
        'support_scope': 'target positives in remaining conjunction; negatives also removed after a rule',
        'single_class_policy': 'upstream cannot fit a constant target; no rules, shared training-majority fallback',
        'paper_alignment': 'GitHub PRISM integrated into project federated flow; author package/parameters unconfirmed'}


def make_model(backend='custom', min_coverage=1, github_min_coverage=10, github_min_prob=.75):
    if backend == 'custom': return PRISM(min_coverage=min_coverage)
    if backend == 'github':
        from github_prism_adapter import GitHubPRISM
        return GitHubPRISM(min_coverage=github_min_coverage, min_prob=github_min_prob)
    raise ValueError(f'Unknown PRISM backend: {backend}')
