# Federated PRISM

[繁體中文](README.zh-TW.md) · [Backend extension guide](docs/algorithms.md)

A small framework for shared preprocessing, local rule learning, stable Union aggregation,
FIRST_MATCH inference and held-out evaluation. It integrates the custom PRISM implementation
and experiment definitions preserved on the lung workstation. The backend contract makes
future algorithms possible without assuming that every algorithm exports the same rule semantics.
This repository does not claim to reproduce an entire paper. PRISM is not described as an extension of DRSA.

**Source recovery (2026-11-29):** the original adapter, simplified heatmap popup and
separate HE viewer are now preserved byte-for-byte under `sources/original/` with their
manifest and historical verification evidence. The source ZIP SHA-256 is
`8576870a78a258a9118b1cb538f5f1227964fc16df8e58633322a796e61dc0b0`.
The upstream PRISM implementation is intentionally absent because the supplied pinned
revision has no explicit license. The framework `github` backend therefore remains disabled;
restoring an adapter file alone does not establish executable backend parity.

Use `python open_original_popup.py` for the recovered **simplified heatmap window**
(synthetic data by default). Use `--results /absolute/path/to/train_80 --dataset pima
--clients 10 --bins 7` to read your saved compatible results. Run this as one command line.
`python open_original_popup.py --preview /tmp/prism-preview.png` renders without a desktop.
The existing `open_popup_simple.py` remains the framework CSV-table viewer.
Install `requirements-popup.txt` for the heatmap viewer, plus the Python-matched OS Tk package
and a CJK font on a graphical machine. No full result grids or real datasets ship here.
See [source recovery](docs/source-recovery.md) for layout and validation limits.

## Flow and layout

```text
headered CSV → complete-case cleaning → train/test + client partitions
  → training-only shared equal-width or HE transform → local custom PRISM
  → stable Union + all sources → FIRST_MATCH + training-majority fallback
  → classification, coverage, IF conflicts and prediction disagreement
```

```text
federated_prism/
  datasets.py                CSV cleaning, labels and source hash
  partitioning.py            split, client allocation, imported row identities
  preprocessing.py           training-only equal-width / empirical-CDF HE
  equal_width.py             unchanged workstation equal-width core
  algorithms/               backend contract, custom adapter/core, unavailable GitHub slot
  aggregation.py            ordered Union, exact identity, source records, IF conflicts
  inference.py              unchanged FIRST_MATCH
  evaluation.py             shared-test metrics
  experiments.py            task expansion, execution and verified resume
experiments/configs/        smoke, workstation check, historical reference defaults
experiments/verify_workstation.py
visualization/popup.py      new CSV summary viewer
examples/                   synthetic data and small readable summary
tests/                     regression fixture and tests (directory: tests/)
docs/                       provenance, data catalog, validation, extension guides
run_experiment.py           VS Code / terminal experiment entry
open_popup_simple.py        VS Code / terminal viewer entry
```

## Environment and execution

Python **3.12.3** and NumPy 1.26.4, pandas 2.2.3, scikit-learn 1.5.2, SciPy 1.17.1
were used for validation. The source syntax requires Python 3.11+; other dependency
combinations allowed by `pyproject.toml` have not been regression validated.
The pinned `requirements.txt` records the validated scientific stack.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e .
python run_experiment.py
python run_experiment.py --config experiments/configs/smoke.json
python -m unittest discover -v
```

In VS Code, open the repository folder, select this environment with **Python: Select Interpreter**,
open `run_experiment.py`, then click **Run Python File**. It runs only the two-task smoke config.
`open_popup_simple.py` similarly opens the included example. Every configured relative data,
partition, output and config path resolves against the repository root, regardless of the shell's cwd.
The public dataset loader also uses that root for relative CSV paths.

## Configuration and data

Edit a copy of `experiments/configs/smoke.json`:

```json
{
  "datasets": [{"name": "my_data", "csv_path": "/path/to/data.csv", "target_column": "target", "drop_columns": ["id"], "categorical_columns": ["nominal_code"]}],
  "clients": [3], "bins": [4], "seeds": [42], "train_fractions": [0.8],
  "backends": ["custom"], "methods": ["equal_width", "histogram_equalization"],
  "workers": 1, "stratify": false,
  "parameters": {"custom": {"min_coverage": 1}}, "output_dir": "results/my_run"
}
```

All list dimensions form a Cartesian product. Task totals are calculated from the config.
There is no automatic full grid. `workers` sets process concurrency; progress prints successes,
failures and elapsed seconds. ETA remains `unknown` until at least two uncached tasks finish;
then it is an elapsed-throughput estimate, not a dataset-specific performance forecast.
Duplicate tasks are rejected. Large configs are intentional user choices.

CSV headers and the target must be explicit. Cleaning retains the original generic loader:
strip strings, normalize missing markers (including `?`, blank and pandas defaults), convert a
column only if every observed entry is numeric, then drop incomplete retained rows. Labels
become strings without relabeling. Duplicates remain. `categorical_columns` explicitly keeps
numeric-coded nominal features as strings after cleaning (e.g. CTG `Tendency`).
Cleaning and label processing precede splitting; no learned imputation is used.

New splits use `train_test_split` with `test_size=1-train_fraction`, optional label stratification,
then `default_rng(seed).permutation(train)` and `array_split` for equal-load clients.
Client allocation itself is not stratified. There must be at least two nonempty clients.
The old standalone splitter limited clients to 2–5; this guard is extended to any valid count,
without changing its random-number operations for previously accepted counts.

For exact historical row identities, set top-level `partition_path` to a JSON containing
`train`, `test`, `clients` and optional `unused` indices into the cleaned CSV. Validation checks
coverage of all rows, disjoint sets, client count and configured training fraction.
The historical batch's fixed shared-test/subsampling schedules are **not regenerated** by the new
splitter; import their partitions. `historical_defaults.json` is a reference record, not executable
input: clients/bins 2–20, seeds 38–42, 80% training, no stratification, custom minimum coverage 1,
both methods and six workers. The safe runnable defaults are the smoke settings.

`docs/datasets.json` records local paths, CSV SHA-256, feature order, nominal features, UCI source
URLs/DOIs, archived license declarations, download times and source hashes for the five newer datasets.
It carries metadata, not patient or sample records. On this workstation the existing CSVs remain under
`/home/lung/prism_runs/he_20261119_141959/data/<dataset>/clean.csv`.
Use an absolute path in config; do not move the historical files. On another machine, obtain the
original archive from the catalog, preserve the documented schema/feature order, perform the dataset's
source-specific extraction, export a headered CSV and verify hashes for exact replay.
The runner does not download data or infer workbook roles. API mirrors may differ numerically from
original archives. The older bundle remains at `/home/lung/prism_runs/legacy_he_20261119_152533`;
its dataset licenses and extraction are not newly verified here. Only generated synthetic data ships.

## Preprocessing and backend semantics

**Equal width:** each numeric feature uses the min/max over all training clients and `linspace`
boundaries. Internal-edge equality goes to the upper bin; out-of-range test values map to the end bins.
Constant features map to bin 1. Nominal values remain strings.

**HE (`histogram_equalization`):** fit the empirical CDF `F_train(x)=count(train <= x)/n_train`
using selected training rows only, including repeated-value counts. Transform both train and test
with that same CDF, then use equal-width bins in [0,1], with internal equality going upward and
`u=1` in the last bin. Constant training columns always map to bin 1. This is not rank-based
quantile/equal-frequency binning. The current batch implementation pools numeric training values
for CDF fitting; it is not a privacy-preserving distributed HE protocol. No equal-frequency method is enabled.

**Custom:** unchanged strict-purity, class-by-class separate-and-conquer PRISM. Candidate selection
maximizes exact class probability (`Fraction`), then target-positive support, with the original deterministic
tie order. Covered positives alone are removed; negatives remain. Each feature occurs at most once per
conjunction. When a pure rule cannot be formed the candidate is discarded and that class stops.
`min_coverage` is a candidate positive-support condition, not a post-training filter. Single-class TRUE
rules retain their original behavior. Rule class/order, stop diagnostics and remaining support are preserved.

**GitHub:** the recovered adapter is preserved in
`sources/original/project/github_prism_adapter.py`. Its manifest identifies
Brett-Kennedy/PRISM-Rules at commit `43ba1c7e352118629b73ba41f17a286dc07e67e0`.
Defaults are `min_coverage=10`, `min_prob=0.75` and upstream `nbins=3`.
The source-machine evidence records reversible tokens to avoid binning numeric IDs again.
The upstream runtime and README were excluded for the recorded license restriction.
The framework backend remains unavailable; this integration does not claim a rerun of the
historical backend tests or two-backend parity. See `docs/NOTICE.md`.

## Rule format and inference

The backend contract exposes `fit_local`, `predict`, `export_rules` and `supports_common_rules`.
A `RuleExport` holds common equality-conjunction rules when lossless, an independent native export,
and backend metadata. See the [English](docs/algorithms.md) / [繁體中文](docs/algorithms.zh-TW.md) guides.
Future non-conjunction backends can decline common-rule export; this Union experiment then rejects them
rather than changing their semantics. No additional learning algorithm is implemented.

Global `rules.json` records ordered conditions, THEN `label`, first-occurrence `support`, `rule_id`,
`order`, preprocessing fingerprint and **all** sources. Each source includes client ID, local rule ID,
its own support and native rule. `local_exports.json` separately retains every local native rule,
backend name, parameter, preprocessing state and custom diagnostics.
Union keeps the first complete IF+THEN occurrence in client/local arrival order. Support values are
not summed; each client's support remains in `sources`. Same IF/different THEN rules remain separate.
IF identity sorts attribute/operator/typed exact value, with a full preprocessing-state SHA-256;
there is no rounded numerical key. This retains boundary and CDF version differences.
FIRST_MATCH takes the first explicit matching rule; otherwise the global training-majority class wins
with lexical tie breaking. Local evaluation uses each client's training majority as fallback.

## Results and denominators

`summary.csv` has one row per requested experiment, including failures. Successful rows identify
backend, config, fingerprint and result directory. `result.json` holds classification metrics;
`predictions.csv` records original cleaned test index, truth, prediction, explicit hit and first global rule ID
(`-1` means fallback). `target_coverage.csv` stores per-class numerators and denominators.
`partition.json`, `preprocessing.json`, `rules.json`, `local_exports.json`, `local_metrics.json`
and `conflicts.json` provide traceability. Blank CSV metric values / JSON `null` mean not applicable.

| Metric | Definition / denominator |
| --- | --- |
| Accuracy | Correct predictions / all shared-test rows, including fallback |
| Balanced accuracy | Mean recall over classes actually present in the shared test |
| Overall Coverage | Rows hit by at least one explicit rule / all test rows; fallback does not count |
| Target Coverage for y | True-y rows hit by any THEN=y rule / true-y test rows, regardless of first-rule winner; zero denominator → null |
| IF rule conflicts | Complete identical IF with multiple THEN labels; `conflict_ratio` = conflict IF groups / all distinct IF groups |
| Shared-IF conflict ratio | Conflict IF groups / IF groups supported by more than one client; zero denominator → null |
| Prediction disagreement | Test rows simultaneously hit by rules with different THEN labels / all test rows; includes different IFs and is separate from IF conflict groups |
| Local Accuracy | Each client's local model evaluated on the **same shared held-out test**, using that client's training-majority fallback |

`local_mean_accuracy_shared_test` is the mean of those local accuracies, not an estimate on each
client's own data distribution. This integration does not add a client-distribution test split.

## Resume and viewer

Resume requires the exact semantic task (including CSV/schema, backend parameters, partition choice),
CSV content hash, optional partition content hash, all framework source hashes and runtime package/Python
versions. Output is stored under a content fingerprint; successful completion records hash every artifact.
Missing or modified artifacts trigger recomputation. Changes to workers/output location do not change model
semantics. Old batch caches are not silently adopted: their runner and cache format remain usable in place.
There is no legacy-to-new cache conversion. Do not run two processes writing the same output directory at once.

```bash
python open_popup_simple.py
python open_popup_simple.py --results /absolute/path/to/results/summary.csv
python open_popup_simple.py --results /home/lung/prism_runs/he_20261119_141959/views/equal_width/train_80/cardiotocography/models.csv
```

The new viewer loads a headered CSV into a scrollable table. Install the OS Tk package corresponding to
Python (typically `python3-tk`) and a Traditional Chinese font such as `fonts-noto-cjk`, then use a graphical
desktop or SSH X forwarding. `--font` selects another installed font. It starts with `examples/summary.csv`;
large results stay external. It is a table viewer; the recovered heatmap window is available through `open_original_popup.py`.
CSV parsing and Python compilation were checked. Those earlier checks did not create a window. The recovered viewer was additionally checked by offline rendering; no interactive GUI acceptance test was performed.

## Validation, reproducibility and limitations

The following workstation validation describes the earlier framework snapshot. Current source recovery
and its separately executed checks are documented in `docs/source-recovery.md`.

```bash
python -m unittest discover -v
python -m experiments.verify_workstation --bundle /home/lung/prism_runs/he_20261119_141959
```

The first command is portable and checks a generated synthetic baseline captured from the original modules,
rule order/content/support, custom diagnostics, predictions, source preservation, zero denominators,
conflict/disagreement separation, train-only transforms and invalid/corrupt cache reuse.
The second is workstation-specific and reads the two archived CTG models (10 clients, 7 bins, seed 38,
1700 training / 426 test rows), verifies the archived artifact hashes and compares exact local/global rules,
source records, per-row predictions, target coverage, classification/IF conflict metrics and shared-test local accuracy.
Equal width: 461 local / 311 global rules, accuracy 0.8685446009389671, 14 IF conflict groups.
HE: 390 local / 319 global rules, accuracy 0.8262910798122066, 3 IF conflict groups.
Both have Overall Coverage 1.0. These are representative checks, not a rerun of the grid.
Machine-readable evidence is in `docs/validation.json`.

The new splitter's client-count guard and explicit categorical schema support are intentional integration changes.
Custom core, equal-width core and FIRST_MATCH remain byte-identical to the captured source.
The original adapter and GUI are now archived with provenance; the third-party runtime/license remain unavailable. Both-backend parity and interactive GUI acceptance remain unverified. Dataset-specific extractors and fixed-test subsampling generation are not bundled.
No third-party backend license is asserted. This is a simulated federated batch pipeline, not a deployment
protocol or privacy guarantee.

Virtual environments, caches, audit trees, per-model artifacts, original datasets, historical results, weights,
archives and runtime screenshots are excluded from Git, except for the small historical synthetic fixture evidence in `sources/original`; nothing in the old runs was deleted. Existing historical
entrypoints remain where they were. `docs/source_manifest.json` records source hashes for later recovery.



## Recovered original sources

Earlier references to missing adapter/GUI apply to the workstation-only snapshot, not to `sources/original`. The upstream runtime source remains absent. The independent HE viewer retains its historical paths; it is archived, not wired to the new runner.
