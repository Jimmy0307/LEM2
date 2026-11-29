# Federated PRISM — Rule-Based Federated Learning for Healthcare

Python 3.11-compatible implementation of the requested federated PRISM pipeline.
Only PRISM is implemented. This is a synchronous, in-process horizontal FL
simulation, not a Flower/network deployment or a claim of exact table reproduction.

## Run using the VS Code button

Open `run_experiment.py`, edit its top-level settings, save, then click
**Run Python File in Terminal**. Select the project Python environment first;
install requirements once using the quick-start steps below. No experiment
command needs to be typed. Each execution creates a new timestamped batch folder
containing dataset/clients/bins/backend/active parameters; each seed has a separate subfolder.
Existing batches are not overwritten. The full output path is printed first. Set CSV_PATH, TARGET_COLUMN
and DROP_COLUMNS to match your actual headered CSV. DATASET is only an experiment
name; it does not select a file or change the loading behavior.

## Switch custom / GitHub PRISM in VS Code

This is **GitHub PRISM 接入論文聯邦流程的對照版本**. It is not confirmed
that the RBFL paper authors used this package, commit, parameters or preprocessing;
it must not be called the paper's original implementation.

Both `run_experiment.py` and `run_paper_grid.py` expose:

```python
PRISM_BACKEND = "github"  # "custom" / "github"
GITHUB_MIN_COVERAGE = 10  # github only
GITHUB_MIN_PROB = 0.75    # github only
MIN_COVERAGE = 1         # custom only; still requires 100% purity
```

Select the project's `.venv` interpreter, edit the settings, save and press
**Run Python File in Terminal**. The launchers default to `github`; the existing
`Config()`/`Client()`/CLI defaults remain `custom` for API compatibility. No new
package installation is needed: upstream uses the existing numpy/pandas dependencies.
The CLI supports `--prism-backend github --github-min-coverage 10 --github-min-prob .75`.

### Source and responsibility

The actual upstream `PrismRules.get_prism_rules()` is called, not a reimplementation.
`third_party/prism_rules/prism_rules.py` is an unchanged byte copy from
[Brett-Kennedy/PRISM-Rules, commit 43ba1c7e352118629b73ba41f17a286dc07e67e0](https://github.com/Brett-Kennedy/PRISM-Rules/tree/43ba1c7e352118629b73ba41f17a286dc07e67e0).
Its SHA-256 is `4b5f9a3db72de0aebb7b3de0bed8a595753b5eb32a8d243574d9cef6331b0aac`.
`SOURCE.json` records repository, commit, Git blob, SHA, retrieval time and zero
source modifications. The pinned tree contains no LICENSE/COPYING or standard
license identifier; its README permits downloading and including the Python file.
See `NOTICE.md` and the unchanged `UPSTREAM_README.md`; no MIT/Apache license is inferred.
The adapter fails explicitly if source bytes differ from the pinned hash.

Our project provides CSV loading, complete-case preprocessing, train/test and
client allocation, global training-only equal-width bins, stable client order,
union identity/order, first-match, training-majority fallback and metrics.
`github_prism_adapter.py` only converts representations, records diagnostics and
handles the documented upstream single-class failure. `backends.py` chooses
models, names outputs and records source/active parameters. `prism.py` remains
unchanged and continues to provide the custom algorithm.

### No second discretization

Upstream normally applies `pd.qcut` to numeric columns with more than 10 values.
Every numeric **global bin ID** is instead encoded as a categorical string
`__global_bin_<id>__`. The per-feature reversible mapping covers all global bins,
including bins absent from a client. Nominal strings keep their original equality
meaning, including unseen test values. Upstream sees no numeric columns, and the
adapter verifies `bin_ranges == {}` and unchanged value coding/row counts.
Rules are converted back to standard integer bin IDs before the shared inference.
Tests prohibit qcut calls, use 12 distinct bins, and cross-check upstream predictions
(with unknowns left unknown) against translated rules. Setting nbins alone is
not used to prevent rebinning; its upstream default 3 remains unused.

### Upstream behavior is retained

The pinned source uses first-appearance value/class coding, floating point
probabilities, a strict `remaining_target_count > min_coverage` outer loop,
selection of the first prefix with maximum probability, and removal of **all**
matching residual rows, including negatives. It can emit impure rules when
min_prob permits. It also breaks before adding the last available feature;
with only one usable feature this can yield no rules. These behaviors are
retained, not patched or replaced by custom behavior.

Upstream removes constant columns, including a single-class target, then raises
KeyError on that target. The adapter records
`skipped_single_class_target_would_be_dropped`, returns **no fabricated rules**,
and lets the shared inference use training-majority fallback. Custom still retains
its original single-class TRUE rule. Source generation does not emit empty rules;
the standard Rule/inference representation still supports an empty conjunction.

### Evidence and output

Fresh output names contain backend and active parameters, and for github the
source commit prefix. No existing result is overwritten by the VS Code launchers.
Every metrics.json records full Config, backend/source, CSV SHA, cleaned-data SHA,
features and split indices. `backend_details.json` adds token maps, original
upstream term tuples/statistics/text, class/term/rule order, constant-column
removal, client IDs and every global-to-local rule occurrence. `rules.json` and
`predictions.csv` retain their existing formats.

Upstream term frequency counts **target positives in the current residual
conjunction**; probability divides that by all rows in that conjunction. It is
not full-local support. Exported diagnostics distinguish residual positive support,
residual matching rows/probability, remaining-target coverage, original-target
coverage, and separately recomputed full-local matching rows/probability.
The legacy Rule.support / local_support_first_occurrence field uses residual
positive count for github. Upstream's printed Support/Coverage prose is retained
verbatim as raw evidence, not treated as a definition of our test coverage.

Coverage always excludes fallback. Per-seed runs.csv and summary.csv include BA,
Accuracy, Coverage, number of rules, mean conditions and confusion matrices
(CM only in per-seed files). Means/SD use ddof=1. With zero rules, mean conditions
is JSON null/CSV blank and status `undefined_no_rules`, not zero. Condition-mean
summaries average only defined per-seed means and disclose n_defined; grid tables
record n_defined_condition_means and the same scope. Other metrics include all runs.

Resume signatures include backend, all parameters, upstream bytes/commit,
adapter/source hashes, CSV and installed versions; cross-backend or mismatched
parameters are rejected. Each backend can run the full 600-experiment grid via
the same Run button, in separate directories. `main.run(..., split_indices=...)`
can replay saved complete partitions for controlled comparisons; omitted means
the original splitter is used. source_row still denotes cleaned positional index.

## Candidate positive support: MIN_COVERAGE (custom only)

For `PRISM_BACKEND="custom"`, set `MIN_COVERAGE = 1` (default) or `10` in `run_experiment.py`, then use the
same VS Code Run button. The value flows through `Config` -> `main.run()` ->
`Client` -> `PRISM`. It must be a positive integer. The CLI also accepts
`--min-coverage 10`. For each candidate `feature=value`, count target-class
positives covered by the **current remaining conjunction plus that candidate**.
Candidates below the threshold are skipped before probability comparison.
Probability, positive-support tie-break and traversal order remain unchanged;
rules still require 100% purity. There is no min-probability relaxation,
post-training support filter, pruning, sorting or change to fallback/coverage.
A single-class client still emits its existing pure `TRUE` rule without testing
candidates; that rule can have fewer than MIN_COVERAGE rows.

`metrics.json` records the threshold in `config` and `evaluation_protocol`.
Each `local_evaluation` item includes per-class `candidate_statistics`:
`evaluated = zero_positive + rejected_below_min_coverage + eligible`.
`stop_reasons` distinguishes `insufficient_positive_support` (positive candidates
exist but none reach the threshold) from `cannot_form_pure_rule` (the existing
inability to reach purity, for example exhausting features with conflicting
labels). Diagnostics include remaining positive count, partial conjunction,
covered rows/positives and the last maximum candidate positive support.
`unresolved` still counts all remaining target positives when that class stops,
not just the rows in the unfinished conjunction.

Each batch saves per-seed `metrics.json`, confusion matrix, global/local rules,
bins and predictions as before; `runs.csv` collects BA, ordinary accuracy,
explicit-rule coverage, number of rules and each confusion matrix.
`summary.csv` gives their mean and **sample SD (`ddof=1`)** over seeds;
a single seed has undefined (blank/NaN) sample SD. Rule coverage excludes fallback.
`OUTPUT_DIR=None` creates a fresh directory; an explicit existing batch is rejected.

For all settings, set the same `MIN_COVERAGE` in `run_paper_grid.py`. Run once
with 1 and once with 10 to create separate full grids (600 runs each).
The threshold is included in run folders, tables, heatmaps and the signed resume
settings; different thresholds cannot be mixed or resumed into each other.
Grid summaries also include accuracy, coverage and rule-count means/sample SD.
Keep all other settings fixed when comparing thresholds. This is a support-threshold
comparison of this implementation, **not an author-confirmed paper setting**.

## PRISM Fig. 1 grid in VS Code

Open `run_paper_grid.py`, select the project's `.venv` interpreter, edit the
settings, save, and click **Run Python File in Terminal**. Install the updated
requirements first (`python -m pip install -r requirements.txt`); matplotlib is
required for PNG/SVG output. This launcher imports the formal project modules,
not the separate `reference_paper_grid/` project.

The default grid is five datasets x clients `[2,3,4,5]` x bins `[2,3,4,5,6,7]`
x seeds `[38,39,40,41,42]`: **600 PRISM experiments**. Every dataset explicitly
sets `CSV_PATH`, `TARGET_COLUMN`, and `DROP_COLUMNS`; the current CSVs all use
`target`, Breast Cancer excludes `id`, and Parkinsons excludes `name`. These
exclusions depend on the actual CSV headers, not its dataset name. `TEST_SIZE`,
`STRATIFY`, `MIN_COVERAGE`, `WORKERS`, and `OUTPUT_DIR` are editable. No baseline algorithm or
preprocessing is changed. Existing RNG behavior ensures identical train/test
indices for one dataset/seed across C/k, and identical client partitions across
k for one dataset/C/seed; the grid checks this consistency at runtime.

`OUTPUT_DIR=None` creates a new `results/paper_grid_<backend and active parameters>_<Taipei timestamp>/` each
time. The full path is printed first, followed by each completed job's dataset,
C/k/seed, global BA and local mean BA. Existing directories are rejected unless
you explicitly set `RESUME=True` and the previous full `OUTPUT_DIR`. Resume
requires matching CSV hashes, settings, relevant source hashes and installed
package versions, and validates saved per-run artifact hashes before skipping
a job. Incomplete/corrupt jobs are recomputed. Source snapshots and versions
are saved in the new grid output; unrelated existing results are not touched.

Every local model is evaluated on the **same global held-out test set** using
the same training-derived global bins. Local fallback is that client's training
majority, with lexicographic label ties; global fallback remains the global
training majority. Local mean BA is the equal-weight client mean, and the gain
is global BA minus that mean. The policy is saved in metrics and the manifest.
`main.run(config)` still returns the original global fields; the optional
`verbose=False` only suppresses terminal output. `run_experiment.py` still runs
its existing multi-seed settings.

Each new grid folder contains:

- `manifest.json`: requested/completed counts, status, exact settings, CSV/code
  hashes, package versions, fallback policies and paper-alignment limitations.
- `implementation/`: source files and requirements used for this grid.
- `runs/<dataset>/c<C>_k<k>_seed<seed>_<backend and active parameters>/`: original global metrics, rules, bins and
  predictions plus `local_rules.json`, `local_predictions.csv`,
  `rule_sources.json` and a checked completion marker. `source_row` remains the
  cleaned positional index after dropna/reset, **not** the original CSV row.
- `tables/runs_global.csv`, `runs_local.csv`, `local_global_comparison.csv`:
  raw global/client scores, local mean and gain; comparison includes each
  positional client's BA (client IDs are not persistent hospitals across seeds).
- `tables/summary_by_dataset.csv`: each C/k mean over seeds and sample SD
  (`ddof=1`) **within one dataset**.
- `tables/summary_all_datasets.csv`: each C/k mean and sample SD (`ddof=1`)
  **over all dataset x seed scores**; default is 25 scores per cell.
- `tables/fig1_global_matrix.csv`: precise global mean matrix; clients 2..5
  top-to-bottom and bins 2..7 left-to-right.
- `figures/fig1_prism_global.png` and `.svg`, plus individual
  `prism_global_<dataset>.png`/`.svg` heatmaps.

Every dataset and seed has equal weight; patients and confusion matrices are
not pooled. CSV scores retain 12 decimal places, while cells show two decimals.
The red/yellow/green scale is 0.50..0.95; colors may saturate but scores are never
clipped. Subset plots disclose actual dataset/seed counts and actual train/test
and stratify settings. Unfinished selected grids do not produce aggregate
tables/figures. This plots **PRISM only**, with no invented LEM2/RIPPER scores.
It is the current implementation's result: author seeds and CKD preprocessing
remain unconfirmed, so it is not a claim of exact numerical paper reproduction.

## Quick start

Unzip, then run from the project directory:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py --csv data/breast_cancer.csv --target target --drop-columns id
python -m unittest discover -s tests -v
```

Breast Cancer requires no external download. The included data/breast_cancer.csv contains 569 rows and 30 numerical features,
exported from sklearn's bundled UCI Wisconsin Diagnostic Breast Cancer.
Runtime loading uses pandas.read_csv, never load_breast_cancer.
Class labels are benign/malignant (not an invented dataset).

## Structure

| File | Responsibility |
| --- | --- |
| datasets.py | Unified explicit headered-CSV loader |
| splitter.py | 80/20 split, equal-load horizontal client partition |
| discretizer.py | Aggregate extrema, broadcast shared equal-width boundaries |
| prism.py | Unchanged custom strict pure-rule PRISM and shared immutable Rule |
| backends.py | Backend selection, output names and source provenance |
| github_prism_adapter.py | Reversible categorical tokens and upstream Rule adapter |
| third_party/prism_rules/ | Unchanged pinned upstream source and notices |
| client.py | Local rows, statistics message, local rule induction |
| server.py | Global bins, training majority, rule union, inference |
| aggregator.py | Stable union preserving client/rule order |
| inference.py | First matching rule and majority fallback |
| metrics.py | Balanced accuracy, accuracy, confusion matrix, explicit-rule coverage |
| config.py | Default experiment parameters |
| main.py | CLI and result export |
| run_paper_grid.py | Editable VS Code entrypoint for the 600-run PRISM grid |
| grid_experiment.py | Validated grid, checked resume and equal-weight tables |
| plotting.py | Global and per-dataset PNG/SVG heatmaps |
| data/ | Data format/source instructions |
| tests/ | Algorithm and explicit CSV interface behavior tests |
| results/ | Example output plus actual run provenance |

## Algorithm and federation boundary

1. Randomly split records into 80% train and 20% test; seed=42. Stratification
   is disabled by default because the paper only states random splitting.
2. Shuffle training indices and distribute using array_split; no lost rows.
   Sizes differ by at most one when train size is not divisible by C.
3. Each client calculates local numeric feature minima/maxima and class counts.
   The server accepts these statistics, not pooled patient records.
4. Server takes minimum of minima / maximum of maxima and builds
   b[j,i] = global_min[j] + i*(global_max[j]-global_min[j])/k.
   The identical fitted discretizer is broadcast to each client.
5. Each client independently learns PRISM rules from its discretized local data.
6. Server performs stable union; client arrival order is 0,1,...,C-1.
7. Discretize test records with unchanged training boundaries. First matching
   rule wins. If none matches, use global training-majority class calculated
   from aggregate class counts. Majority ties use lexicographic label order.
8. Balanced accuracy is the mean class recall. Coverage counts explicit-rule
   matches only. Confusion matrix rows=true, columns=predicted.

This is one statistics round and one rules round, not iterative FedAvg. Raw rows
remain at Client objects in the simulation; all objects share one process, so this
is an algorithmic boundary rather than technical privacy isolation. Class counts
are an extra aggregate message needed for the requested global majority default.

## Custom PRISM choices and reproducibility limits

For each class, reset the working set to all local records. Grow each conjunction
by choosing the attribute-value condition maximizing P(class|current conjunction
AND condition), then maximizing number of covered positive examples. Residual
ties follow original feature-column order and lexicographic string value order.
Ratios are compared exactly with Fraction, avoiding floating-point tie ambiguity.
Each feature occurs at most once per rule. Stop growing only when all covered
rows belong to the target class. Remove covered target rows, and repeat.
Negative examples remain available for all rules of that class.

Discretization can give identical feature vectors opposite labels. If the greedy
candidate cannot reach 100% purity after exhausting available features, no impure
rule is emitted: stop induction for that class and record the remaining positive
count in unresolved_local_positives. This conservative termination policy can
leave other positives uncovered; it is explicitly an implementation choice for
an otherwise undefined case, not a claim about the authors' source code. A
single-class client may legitimately produce an empty-conjunction TRUE rule;
that is an explicit learned rule and counts toward coverage.

Rules are deduplicated using sorted condition pairs AND class, ignoring local
support. Opposite conclusions with identical antecedents are retained and
resolved by first-match. Conditions inside a rule can have different order and
still deduplicate. No global specificity sorting, voting or pruning is applied.
Local order is the PRISM induction order. Local support in rules.json comes from
the first occurrence and is not pooled global support.

Numeric bins are 1..k. Intervals are left-closed/right-open except the final upper
endpoint; equality at an internal boundary goes to the higher bin. Values outside
the training range are clipped into the first/last bin. Constant training columns
map to bin 1. Missing/infinite inputs are rejected. All extrema and fallback
counts come from training clients; test records never fit bins or defaults.

The paper's Sections 3.1–3.4 support extrema aggregation, equal-width bins,
PRISM, union and sequential inference. Section 4.2 uses C in {2,3,4,5}, k in
{2,3,4,5,6,7}, and five random splits, implemented using Flower. This project
follows the user's initial C=3, k=4 run and NumPy/pandas/sklearn stack. Exact seeds,
PRISM source, tie policy, bin endpoints, default class details and preprocessing
are not specified fully in the supplied paper. Its aggregation prose describes
identity by conditions; this project follows the user's more explicit identity
including class. Do not treat a single run as a reproduction of paper averages.

## Example actual run

Default run, verified in this environment (Python 3.12.14, NumPy 2.3.5,
pandas 2.2.3, sklearn 1.8.0):

```text
Train: 455 | Test: 114 | Client sizes: [152, 152, 151]
Number of Rules: 65
Coverage: 1.0000 (100.00%)
Balanced Accuracy: 0.9348
Confusion Matrix (rows=true, columns=predicted):
           benign  malignant
benign         70          1
malignant       5         38
```

The code targets Python 3.11 and requirements.txt pins Python-3.11-supported
packages. Python 3.11 was not available here, so a literal 3.11 execution with
those pinned versions has not been verified. Syntax was checked for 3.11.
Eight tests pass in the actual environment. Rule counts differ from the paper's
15.0 mean PRISM rules for WDBC across all seeds/bins/clients; this is unresolved
numeric parity, not evidence of matching the authors' exact implementation.

## Configuration and output

```bash
python main.py --csv data/breast_cancer.csv --drop-columns id --clients 2 --bins 5 --seed 7 --output results/new_wdbc_run
python main.py --dataset ckd --csv data/ckd.csv --target target --output results/new_ckd_run
python main.py --dataset parkinsons --csv data/parkinsons.csv --target target --drop-columns name --output results/new_parkinsons_run
python main.py --dataset my_study --csv data/my_table.csv --target diagnosis --drop-columns patient_id --output results/new_study_run
```

Data instructions are in data/README.md. Only the WDBC full dataset run is
verified in the original audit. The unified loader requires an explicitly
specified local CSV; there is no fallback, download or dataset substitution. Particularly,
CKD retains the original 24 predictors: the paper's reported 195 rows/22
features cannot be reconstructed without its preprocessing specification.

Each run overwrites files inside its selected output directory:

- metrics.json: configuration, CSV source/hash, split indices, client sizes, diagnostics
  and all metrics; allows auditing training/test disjointness.
- bins.json: shared numeric boundaries used by every client.
- rules.json / rules.txt: ordered global rules in machine/human-readable form.
- predictions.csv: positional record index after complete-case deletion/reset,
  true/predicted class,
  explicit-rule match indicator and matching rule ID (-1 means default).
- local_rules.json / local_predictions.csv: each local model on the same global test.
- rule_sources.json: client sources of each ordered global rule.

To compare five seeds, use a distinct --output directory for each run. Seeds
must be reported; {0,1,2,3,4} would be your selected seeds, not recovered author
seeds. Changing client arrival order may change predictions and must be logged.

## Sources

Supplied paper: Rule-Based Federated Learning for Healthcare, Sections 3–4,
DOI https://doi.org/10.1007/978-3-032-29921-5_38.
The supplied rough-set introduction is not required for the PRISM-only scope.
Dataset provenance: see data/README.md and
https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_breast_cancer.html.


## Explicit CSV settings for every dataset

In run_experiment.py set CSV_PATH, TARGET_COLUMN and DROP_COLUMNS.
Relative paths resolve against the project folder; absolute paths also work.
All CSVs must have unique, nonempty headers. TARGET_COLUMN must exactly match a
header. DROP_COLUMNS must contain only existing columns and cannot contain the
target; use () for no exclusions or ("id",) for one exclusion. No id/name columns
are automatically excluded. A missing path, target, excluded column or all-excluded
features raises an error. CLI --csv is required; Config with no csv_path also
raises an error. DATASET may be any experiment name, without registering it.

Labels are converted to strings without semantic mapping: B/M stay B/M and
Cleveland 0 through 4 stay separate classes. Target aliases such as status,
classification and Outcome are not renamed; specify the actual header.
Numeric predictor columns are converted only when all observed values are numeric;
other predictors remain categorical. The target is removed from predictors.

All datasets use the former generic missing-value policy: pandas missing markers,
?, empty/whitespace-only fields and NA are cleaned, explicitly excluded columns
are removed, and rows missing any remaining feature or target are dropped before
splitting. No imputation is performed. The old WDBC loader instead rejected
missing values; it also required numeric predictors and exactly two classes.
Those dataset-specific restrictions no longer apply. Headerless Cleveland/Pima
files must receive explicit headers before loading. Zeros are not treated as missing.

metrics.json logs resolved CSV path, SHA256 and feature names. The VS Code
launchers create new batch directories by default. Low-level main.run(config)
still writes into the explicitly supplied config.output_dir; use a new directory
for each comparison. Existing historical results are retained.
