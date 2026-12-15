# Changelog

All notable changes to NullTrace are documented in this file.

## [0.1.0] - 2026-12-15

### Added
- **6-bit Modality Semilattice** (`Modality`): `INAPPLICABLE`, `CONFIRMED_ABSENT`, `UNOBSERVED`, `WITHHELD`, `LOST`, `CONFLICTED` partitioned into existent-opaque vs non-existent classes.
- **Partial-Knowledge Domains** (`Interval`, `BoolDomain`, `ChoiceSet`, `Unconstrained`) with sound supervaluation, singleton collapse, and zero-division guarding.
- **Persistent Provenance DAG & Streaming Summaries** (`Origin`, `TraceNode`, `TraceSummary`) with $O(1)$ node construction and $O(U)$ aggregation attribution.
- **Negative-Aware Streaming Aggregations** (`n_sum`, `n_mean`, `n_min`, `n_max`, `n_count`, `n_count_true`, `n_any`, `n_all`) with exact feasible bounds and MNAR `bias_detected` diagnostics.
- **Expectation Diff Materializers** (`FieldExpectation`, `SequenceExpectation`, `HeartbeatExpectation`, `CausalPairExpectation`) and `EpistemicRecord`.
- **Reconciliation Engine** (`reconcile`) generalizing Belnap 4-valued logic with interval/choice-set intersection.
- **Codecs & CLI** (`to_json`/`from_json`, HL7 FHIR `data-absent-reason` bidirectional adapter, 8-byte IEEE-754 quiet NaN 51-bit payload codec, `nulltrace` CLI).
- **Interactive Documentation Website** (`site/`) and GitHub Actions CI, Pages, and Release workflows.
