# Status and limitations

Milestones 1–5 are NOT COMPLETE. V4 wide candidate `9704d2781945620f0b5cedde047480d3c9dae990` is absent from the local Git object database. No Spark host/SSH access was found in the current SSH configuration. Census status, actual V4 runtime imports, hardware capabilities, input data, full candidate sets, and actual remaining job count are unknown. Local V3.1 is only a provisional inventory baseline and must not be deployed as V5.

The inventory is limited to arm-level JSON found under a user-supplied root. It does not inspect budget-level-only evidence or prove consistency, completeness, unique jobs, safe cross-control reuse, or the existence of unrecorded candidates. F1 global candidate counts cannot be recovered from per-client model fields. Corrupt or empty arm files are explicitly reported. The 6 Docker parity differences remain unresolved; the historical formal audit conclusion is not changed.

NOT_IMPLEMENTED: reduct-only runner and independent reduct/rule checkpoints, exact solver portfolio, resume, batch planner, resource guard, all parity/benchmark suites, V4 merge, Spark hardware report, ARM64 deployment package and full requested documents. No speedup, solver correctness or formal acceptance is claimed. No Census, pilot, or full experiment was started or modified.
