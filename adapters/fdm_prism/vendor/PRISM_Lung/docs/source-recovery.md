# Original source recovery

[繁體中文](source-recovery.zh-TW.md) · [README](../README.md)

## What was added

The user supplied `federated_prism_original_sources.zip`, SHA-256
`8576870a78a258a9118b1cb538f5f1227964fc16df8e58633322a796e61dc0b0`.
All 77 archived files are preserved under `sources/original/`. The 52 first-party files
listed in its manifest are byte-identical to the supplied hashes. The ZIP itself is not committed.
Absolute paths in the original manifest refer to the source computer, not this checkout.

| Location | Role |
| --- | --- |
| `sources/original/project/` | Original custom PRISM, GitHub adapter, shared modules and historical tests |
| `sources/original/Custom_Conflict_Popup_v3/` | Original GUI modules, including simplified viewer and historical advanced views |
| `sources/original/audit/workstation_handoff_20261119_141959_736573/` | Independent HE viewer, selected preprocessing sources and settings |
| `sources/original/examples/` | Synthetic three-class saved tables; no real patient records |
| `sources/original/evidence/`, `verification/` | Historical provenance and source-machine verification evidence |
| `sources/original/manifest.json` | Source paths, SHA-256, pinned third-party revision and omissions |

## Entry points

```bash
python -m pip install -r requirements-popup.txt
python open_original_popup.py
python open_original_popup.py --results /path/to/train_80 --dataset pima --clients 10 --bins 7
python open_original_popup.py --preview /tmp/prism-preview.png
python -m unittest discover -v
python tools/verify_original_sources.py
```

VS Code: select the project Python, open `open_original_popup.py`, and use **Run Python File**.
The default is synthetic data with two saved seeds. Existing compatible `models.csv`, summaries,
attribute bins, per-client indices and Target Coverage tables can be read from another folder.
Missing evidence stays missing; a viewer does not train models or fill unexecuted heatmap cells.
A native window requires the Python-matched Tk OS package, CJK font and desktop/X forwarding.
The simplified entry does not expose regression or equal-width/equal-frequency comparison buttons.
Historical advanced modules remain in the archive for provenance.

`open_popup_simple.py` remains the framework table viewer. The separate HE viewer is archived
with its original paths and is not automatically launched or migrated to the framework runner.
Original scripts and the historical verification script may require their original source paths.
Use the root portable entry and current tests for this checkout.

## Checks and limits

Current checks: original source manifest hashes, complete ZIP extraction parity, byte equality
of the recovered and framework custom/equal-width/FIRST_MATCH cores, seven existing framework
regression tests, recovered synthetic three-class/attribute/client/Local Accuracy evidence,
and offline heatmap rendering. Current test results are recorded in `source_recovery_validation.json`.
No full training grid, real-data replay or interactive desktop acceptance was run here.
Historical JSON/log assertions are explicitly not counted as newly executed checks.

The original adapter is recovered but the framework `github` factory stays disabled. The pinned
upstream runtime is absent; no third-party source or license has been invented or redistributed.
Do not infer GitHub executability from a successful custom or synthetic-viewer test.
No running workstation process, existing experiment output or original file was changed.
