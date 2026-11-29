# PRISM_Lung adapter for FDM API v1

[繁體中文](README.zh-TW.md)

This optional wheel registers `prism` through the FDM entry-point registry. It calls the existing **custom** backend from `xinwen0317/PRISM_Lung`, pinned to commit `1bc47e0f0849afba1217cac49b87f73b9d3fa887`. It does not implement the unavailable third-party GitHub backend or claim a reproduction of a particular paper. No FDM Core or frozen LEM2 result is changed.

## Install and run

Use Python 3.12 in an independent virtual environment. Obtain PRISM_Lung using your authorized Git access; do not add credentials to requirements or Git. Pin its checkout before installation. `federated-prism` is a prerequisite supplied by that repository, not an assumed public PyPI package.

```bash
# FDM checkout: feature/prism-adapter, based on research/modular-platform-handover-20261123
python3 -m venv .venv
.venv/bin/python -m pip install -r /path/to/PRISM_Lung/requirements.txt
.venv/bin/python -m pip install /path/to/PRISM_Lung
.venv/bin/python -m pip install '.[test]' ./adapters/fdm_prism
.venv/bin/fdm algorithms
.venv/bin/python -m pytest -q adapters/fdm_prism/tests
```

The adapter pins the runtime and hashes every `federated_prism/*.py` source recursively. A changed dependency fails closed before checkpoint identity/reuse, even if its package version was not bumped. Validate/version a new adapter for an upstream upgrade. Both packages can be built as wheels and installed on other machines; no workstation path is embedded in the adapter.

Run the checked-in example from the FDM repository root:

```bash
.venv/bin/fdm run --case adapters/fdm_prism/examples/case.json --output /tmp/fdm-prism-example
```

Change `algorithm` in the case JSON to `prism`, select a supported `scenario`, and use PRISM-specific options. Only synthetic rows are shipped. For real data explicitly set CSV, target and feature names. Output goes to a new FDM namespace; legacy PRISM artifacts and LEM2 checkpoints are not converted.

## Contract and preserved content

Supported modes: CENTRALIZED, FED_IID, FED_A05, FED_A01. FDM supplies the training frame and ordered clients. The adapter verifies their row multiset, performs no new splitting, and learns one actual local model per supplied client. CENTRALIZED uses one model; federated modes require at least two clients.

Options: `bins` (integer >=2, default 4), `method` (`equal_width` or `histogram_equalization`, default equal_width), `min_coverage` (positive integer, default 1), `categorical_columns` (explicit numeric-coded nominal features, default []). Missing values and non-finite numeric predictors are rejected. FDM reads the explicit headered CSV; it does not invoke PRISM_Lung's historical complete-case/string-normalization loader. Supply audited, consistently prepared rows for cross-framework comparisons. Unknown options, including LEM2 policies/reduct settings, fail rather than being silently applied. Inference requires exactly the declared feature columns and has no target access.

The adapter reuses PRISM_Lung's SharedPreprocessor, CustomPRISM, stable Union and FIRST_MATCH functions. Equal-width boundaries or empirical-CDF HE are fitted only on supplied training clients. HE pools numeric training values; this is an offline simulation, not a privacy-preserving protocol. Native min-coverage semantics, local rule ordering/support, first-occurrence Union ordering, complete source records and training-majority fallback are retained. No LEM2 reduct or LEM2 voting policy is introduced.

FDM's splits and IID/Dirichlet partitions differ from PRISM_Lung's original unstratified splitter. This adapter does not claim to reproduce historical grids merely by using the same seed. Parity tests supply **identical train, clients and test rows** to both implementations. Changing partitions is a separate research contract, explicitly recorded in FDM receipts.

Predictions expose all matching-rule class candidates and explicit rule coverage. FDM `conflict` means per-test-row multiple candidate labels; it is not PRISM's identical-IF conflict ratio. Native IF conflict groups, rules, per-client native exports and preprocessing state are retained in `model_diagnostics`. Fallback predictions do not count as explicit coverage. Classification is FIRST_MATCH only; test labels are used only after fitting for evaluation.

## Verification and collaboration

Tests compare ordered rule records (including support/provenance), preprocessing, per-row predictions, coverage/candidates and classification/IF conflict metrics against PRISM_Lung's direct execution. They also check leakage boundaries, invalid inputs, dependency drift, installed-wheel discovery, batch/resume and majority comparisons. See VALIDATION.md for actual evidence and limitations.

This integration does not grant a new license to PRISM_Lung or FDM. The upstream unavailable backend remains excluded. Confirm redistribution terms with maintainers before public redistribution. Keep raw third-party data, credentials, environments and large artifacts out of Git.

Review target: `research/modular-platform-handover-20261123`. This branch is for collaborator review; it is not an automatic merge or a completed large benchmark.

For simultaneous legacy LEM2 discovery in a source checkout, use `PYTHONPATH="$PWD" .venv/bin/fdm algorithms`. A core-only wheel correctly reports LEM2 MISSING_ENGINE until the separate legacy engine is available; PRISM remains usable without it.
