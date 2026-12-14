# Initial verification

Local Windows Python 3.14.2, pandas 3.0.3, numpy 2.4.6. `python -m pytest tests/test_v5_inventory.py tests/test_reduct.py -q`: 4 passed. This tests conservative classification of selected-only evidence, timeout, F1 scope, malformed evidence and non-exact controls; it does not validate V4 or establish full research parity.

Read-only scan of `D:/Desk/LEM2_REMOTE_EVIDENCE_20261209` generated `LOCAL_V31_REDUCT_INVENTORY.csv`: 2,594 selected-only scope records, 10 records with no recoverable reduct and one unreadable or unrecognized arm file. These are evidence records across existing copies, not independent completed jobs or Census counts. Source SHA-256 and identity are recorded per row. No source file was modified.
