# Layer 2 — controlled rule induction comparison (candidate)

Base: feature/prism-adapter @ 1837ace4. Independent, additive research lane; native PRISM, native LEM2, FDM API v1 and historical CSV/checkpoints are not modified.

## Design

One shared, train-only EQUAL_WIDTH discretizer (3 bins by default, legacy right-closed boundary); fixed source rows and outer split; frozen full-scale client allocation including explicitly recorded constrained retry. For each algorithm run ALL_FEATURES and per-client exact minimum-cardinality REDUCT. Both arms use all declared columns as input budget; no silent six-column cap. Reduct exceeding the configured exact search limit fails, never silently approximates. The same rule contract, stable UNION, pooled positive support, six existing fedrs resolvers and A/B2 TRUE variants are applied. RIPPER default class is metadata only. One induction per case, twelve output rows; no test-based selection.

- lem2: frozen induction, no change.
- prism: vendored Custom PRISM core on the shared discrete table, not the native adapter's preprocessing/predictor. This is a controlled variant, not the historical PRISM experiment.
- ripper_prototype: the supplied student script's FOIL/prefix pruning/positive-only covering/simplified DL/one-pass optimization extracted into a deterministic candidate. Vector masks and caller seed replace repeated row loops and fixed seed. Tiny stratified splits fail explicitly; single-class and empty-feature cases export no explicit rules (native default metadata). It is NOT canonical RIPPER/JRip and cannot support a standard-RIPPER conclusion. Independent reference parity and corrected canonical MDL/covering/optimization are a separate release gate.

Train, validation and test coverage (explicit hit, nonempty, TRUE-only, candidate and conflict) are separately exported; all six metrics are computed on test. Validation is descriptive only. Pooled support remains an offline simulation, not a secure federated protocol.

## Run

Use the Python 3.12 PRISM adapter install instructions (including the vendored dependency), from repository root with legacy modules importable. This is not a standalone wheel-only engine.

    PYTHONPATH="$PWD" python -m pytest -q tests/test_layer2_controlled.py
    PYTHONPATH="$PWD" python -m federated_decision_making.layer2 --manifest experiments/layer2/smoke.json --output outputs/layer2_smoke

Outputs: per-case immutable JSON, CONTROLLED_RESULTS.csv (FULL19 + arm/variant/run metadata), exact FULL19 per arm and variant, SPLIT_COVERAGE.csv, RUN_INDEX.json, CONTROLLED_SUMMARY.json. Pair SHA includes source, row IDs (ordered), clients, preprocessing, seed, scenario, engine and runtime. For comparison also explicitly fix arm-specific options; do not select winners from Test or combine duplicate arms. CSV input is the same reviewed cleaned source for all algorithms. Failed cases are not zero scores. Re-run verifies checkpoint identity and content hash before skipping training. Isolated POSIX model deadline defaults to 2700s; failure is explicitly recorded. Export tables are separated by manifest SHA; exact paired algorithm and reduct effects are produced in PAIRED_EFFECTS.csv (one arm per pair/algorithm/mode). Spark/Docker remain unverified. Run small pilot first; smoke uses 360 synthetic rows and seed 38, not a real benchmark. Tiny stratified RIPPER clients can fail and are reported rather than silently repartitioned. never launch 188x42 until review, resource limits and RIPPER canonical validation. Dense pooled support has a configurable allocation guard (not a whole-process memory limit). Exact REDUCT defaults to 12 attributes maximum, configurable by a reviewed manifest.

Status: candidate implementation; tests included but runtime/CI must be independently verified. Do not merge or report full benchmark completion solely on this commit.


## RIPPER controlled v2 correction

The pilot defaults to ripper_corrected; the historical ripper_prototype remains callable and unmodified. Method changes: deterministic local class-aware split (singleton retained in grow; no prune if impossible), residual removal of all covered rows within and across classes, enumerative data code (error count + log2 binomial positions in covered and uncovered groups), integer prefix code for rule/condition counts plus subset code, repeated replacement/revision on residual rows (two rounds), residual growth and DL-based deletion. Default classes remain metadata, not unconditional votes. All-feature and reduct arms use identical input rows, no resampling of clients. Empty learned rule sets are valid explicit NO_EXPLICIT_RULES outcomes; their scores use the shared majority fallback and are separately reported, not counted as successful induction.

The method is a corrected RIPPER-style research variant, not exact Cohen RIPPER or Weka JRip. Weka uses different RuleStats dataDL/theoryDL, smoothed pruning and specific optimization details: https://weka.sourceforge.io/doc.dev/weka/classifiers/rules/JRip.html and https://weka.sourceforge.io/doc.stable-3-8/weka/classifiers/rules/RuleStats.html . Canonical JRip reference parity remains separate; do not label v2 as standard RIPPER. No test-set tuning. Real pilot must pass all 72 cases; original 68/72 pilot and original student approximation are retained in history. Dataset and seed are unchanged.


## High-feature acceptance (seed 38)
Wine: all 13 original attributes; Cancer: first 12 and all 30. Use shared bins and splits. Exact REDUCT with explicit EXACT_CACHE is enabled for 12/13 attributes (hard maximum 16), sorted feature input to preserve canonical lexicographic choice. GREEDY_POS is a distinct experimental mode, used for 30; it preserves exact integer training POS but does not prove minimum cardinality. The 30-feature exact arm is deliberately not scheduled. Existing REDUCT retains canonical default. Report per-client selected dimension, POS checks, phase times, class counts, stop/deletion reasons and native ordered central RIPPER versus shared policy. The previous 6-feature failure is reconstructed on train only. No test-driven tuning or standard JRip equivalence claim.


## RIPPER native default class (2026-11-30, opt-in arm)

Finding from the integration trial: ordered RIPPER learns rules only for the non-default classes and
answers "everything else" with its default class. In this lane the default was metadata only, so
uncovered rows fell back to the shared pooled majority. On Iris (seed 38, CENTRALIZED) the learned
rules covered setosa and versicolor, the three classes tie in train, the shared fallback picked
setosa, and 9/30 test rows were scored against the wrong "everything else" class.

`options.default_class` makes this explicit and separately identified:

- `SHARED_MAJORITY` (default, historical contract; never written into options, so the *options*
  identity is unchanged): pooled-majority fallback, same as LEM2 and PRISM. Note: the run ID also
  includes the engine code hash, which changes with this (or any) code edit, so checkpoints written
  before this commit are re-run rather than skipped; this is the lane's existing fail-closed policy.
- `NATIVE_RIPPER_DEFAULT` (ripper_corrected only; ripper_prototype's tie order follows row order and
  is rejected): fallback = each client's native
  RIPPER default weighted by client training rows; ties by pooled class frequency, then RIPPER's own
  order (lexicographically last). CENTRALIZED reproduces the native default exactly.

The default is never added to the rule union (no TRUE rule, no vote). Rules, coverage, conflict and
the pair SHA are identical between the two arms; only no-match rows (and ties that include the
fallback class) can change. Fallback class and its source are in `model_diagnostics.default_class`
and `default_class_source`. LEM2/PRISM reject the option.

Pilot: `experiments/layer2/ripper_default_pilot.py` (Iris / Wine first 6 / Breast Cancer first 6,
seeds 38-47, both feature modes, four scenarios; LEM2, PRISM and both RIPPER arms on identical pairs;
means only). This does not make ripper_corrected canonical RIPPER/JRip; reference parity remains open.
