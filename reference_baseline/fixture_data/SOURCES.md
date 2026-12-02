# Fixture data sources and licences

These three small public tables are kept only so the golden fixtures can be reproduced. They are SHA-verified by `DatasetRegistry` through the `*.json` metadata next to each CSV.

| File | Original dataset | Source | Licence |
|---|---|---|---|
| `UCI20__iris.csv` | Iris (Fisher, 1936) | UCI Machine Learning Repository, doi:10.24432/C56C76 | CC BY 4.0 |
| `UCI20__haberman.csv` | Haberman's Survival | UCI Machine Learning Repository, doi:10.24432/C5XK51 | CC BY 4.0 |
| `PMLB__bupa.csv` | Liver Disorders (BUPA) | PMLB (Penn Machine Learning Benchmarks), redistributing UCI doi:10.24432/C54G67 | CC BY 4.0 (UCI); PMLB code MIT |

- No personal data is involved; all three are public, anonymized benchmark tables.
- The DRSA fixtures use two kinds of data:
  - the 17-object example table from Greco et al. (2001), as encoded in the paper baseline;
  - synthetic tables generated from fixed seeds, created in `reference_baseline/golden.py`.
