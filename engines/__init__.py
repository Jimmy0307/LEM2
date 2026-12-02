"""Exact multi-backend engines (2026-12-02).

The CPU reference baseline (`reference_baseline/`, golden `cpu-reference-golden-v1-20261202`) is the only source of
truth.  Engines here re-express the SAME algorithms on top of interchangeable compute primitives
(`engines.primitives`): backends compute integer counts / set algebra only, every decision (argmax, tie order,
stopping rule, rule order) is taken on the host by code that mirrors the reference line for line.

Nothing here may change a rule, a rule order or a prediction.  Behaviour-changing ideas belong to separately
versioned `enh-*` packages (Phase 5), never to this package.
"""
ENGINE_VERSION = "exact-engine-v1-20261202"
