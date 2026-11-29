"""Export scientific PRISM heatmaps; color limits never alter score values."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


def heatmap(ax, matrix, title, clients, bins):
    values = np.asarray(matrix, dtype=float)
    if not np.isfinite(values).all():
        raise ValueError('Cannot plot an incomplete matrix')
    image = ax.imshow(values, origin='upper', aspect='auto', interpolation='nearest',
                      cmap='RdYlGn', vmin=.50, vmax=.95)
    ax.set_xticks(range(len(bins)), labels=bins)
    ax.set_yticks(range(len(clients)), labels=clients)
    ax.set_xlabel('Number of bins'); ax.set_ylabel('Number of clients')
    ax.set_title(title, pad=15)
    for i in range(len(clients)):
        for j in range(len(bins)):
            value = values[i, j]
            ax.text(j, i, f'{value:.2f}', ha='center', va='center',
                    color='white' if value > .90 or value < .55 else 'black', fontsize=12)
    ax.set_xticks(np.arange(-.5, len(bins), 1), minor=True)
    ax.set_yticks(np.arange(-.5, len(clients), 1), minor=True)
    ax.grid(which='minor', color='white', linewidth=1)
    ax.tick_params(which='minor', bottom=False, left=False)
    return image


def create_figures(per_dataset, combined, names, clients, bins, seeds, output,
                   test_size, stratify, full_requested_grid, min_coverage=1,
                   prism_backend='custom', github_min_coverage=10, github_min_prob=.75):
    """Require complete selected cells; disclose actual averaging and split settings."""
    if len(combined) != len(clients) * len(bins) or not (combined.n_scores == len(names) * len(seeds)).all():
        raise ValueError('Incomplete selected global grid: figures not produced')
    if len(per_dataset) != len(names) * len(clients) * len(bins) or not (per_dataset.n_seeds == len(seeds)).all():
        raise ValueError('Incomplete selected per-dataset grid: figures not produced')
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    selected = 'Requested 600-run grid' if full_requested_grid else 'Selected subset (not the full requested grid)'
    active = (f'custom min_cov={min_coverage}' if prism_backend == 'custom'
              else f'github min_cov={github_min_coverage}, min_prob={github_min_prob}')
    split = f'Train/test={(1-test_size)*100:g}%/{test_size*100:g}%; stratify={stratify}; {active}'
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11, 'svg.fonttype': 'none'})
    entries = [('fig1_prism_global', 'Federated PRISM - global balanced accuracy', combined,
                f'Equal mean: {len(names)} datasets x {len(seeds)} seeds = {len(names)*len(seeds)} scores/cell')]
    entries += [(f'prism_global_{name}', f'Federated PRISM - {name}',
                 per_dataset[per_dataset.dataset == name],
                 f'Equal mean: {len(seeds)} seed scores/cell') for name in names]
    for filename, title, frame, count in entries:
        matrix = frame.pivot(index='clients', columns='bins', values='mean_balanced_accuracy').reindex(index=clients, columns=bins)
        fig, ax = plt.subplots(figsize=(9.4, 6.0))
        fig.subplots_adjust(left=.10, right=.86, bottom=.29, top=.86)
        try:
            image = heatmap(ax, matrix, title, clients, bins)
            fig.colorbar(image, ax=ax, fraction=.05, pad=.04, label='Balanced accuracy')
            fig.text(.5, .20, count, ha='center', fontsize=10)
            fig.text(.5, .15, f'{selected}; {split}', ha='center', fontsize=9)
            fig.text(.5, .10, 'Current implementation; author seeds and CKD preprocessing are not fully confirmed.', ha='center', fontsize=9)
            fig.text(.5, .05, 'Color scale 0.50-0.95; colors saturate outside limits, numeric scores are preserved.', ha='center', fontsize=9)
            for suffix in ('.png', '.svg'):
                fig.savefig(output / (filename + suffix), dpi=240, facecolor='white')
        finally:
            plt.close(fig)
