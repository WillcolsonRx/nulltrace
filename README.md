<div align="center">

# NullTrace

**Negative Information Engineering for Python.**  
Ultra-lightweight, zero-dependency algebraic & provenance engine for information that is **absent, unknown, unobserved, withheld, lost, inapplicable, or conflicting**.

[![CI](https://github.com/WillcolsonRx/nulltrace/actions/workflows/ci.yml/badge.svg)](https://github.com/WillcolsonRx/nulltrace/actions/workflows/ci.yml)
[![Website](https://img.shields.io/badge/Website-Interactive%20Workbench-FF5A1F?style=flat)](https://willcolsonrx.github.io/nulltrace/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=flat)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-0%20(stdlib%20only)-brightgreen?style=flat)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[**Interactive Website & Live Workbench →**](https://willcolsonrx.github.io/nulltrace/) · [**Formal Spec**](docs/SPECIFICATION.md) · [**Benchmarks**](docs/BENCHMARKS.md) · [**Changelog**](CHANGELOG.md)

</div>

---

## Why NullTrace Exists

Conventional systems collapse every reason for non-presence into a single amnesic marker (`NULL`, `None`, `NaN`, or a 1-bit Arrow validity bitmap). That creates three silent failure modes:

| System | Silent Dropping (`AVG` / `SUM`) | Partial Bounds (`[65, 90]`) | Modality (`WITHHELD` vs `N/A` vs `LOST`) | Causal Provenance | Structural Gap Diffing |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **SQL `NULL` / Pandas** | Drops silently (MNAR bias) | No | No | No | No |
| **IEEE-754 `NaN`** | Collapses output to `NaN` | No | No | No | No |
| **Arrow 1-bit Bitmap** | 1 bit (`present` / `null`) | No | No | No | No |
| **NullTrace** | **Bounds + `bias_detected`** | **Yes (`Interval` / `ChoiceSet`)** | **6-bit Semilattice** | **$O(1)$ DAG + $O(U)$ Summary** | **Yes (`Expectation`s)** |

**NullTrace reverses the binary-null assumption.** Every absent or omitted datum becomes a first-class **`Neg(modality, domain, trace)`** alongside **`Known(value)`**:

```mermaid
flowchart LR
    Raw["Raw / Stream / FHIR / Expect Diff"] --> Lift["Lift / Materialize"]
    Lift --> Known["Known(v)"]
    Lift --> Neg["Neg(Modality, Domain, TraceNode)"]
    Known --> Alg["Supervaluation Algebra (+, *, /, min, &, |, ==)"]
    Neg --> Alg
    Alg -->|"Singleton collapse"| Known
    Alg -->|"Sound enclosure + DAG"| Neg
    Known --> Agg["Streaming Aggregations (n_mean, n_sum, n_min, n_max)"]
    Neg --> Agg
    Agg --> Report["AggregateReport: Exact Bounds + MNAR bias_detected + Provenance"]
```

---

## Installation

Zero external dependencies (`Python >= 3.11`).

```bash
# Directly from GitHub (or install a wheel from Releases)
pip install git+https://github.com/WillcolsonRx/nulltrace.git
```

Or clone and run without installing anything:

```bash
git clone https://github.com/WillcolsonRx/nulltrace.git
cd nulltrace
PYTHONPATH=src python -m unittest discover -s tests -v
```

---

## Quickstart

```python
from nulltrace import (
    Interval, known, withheld, inapplicable,
    n_mean, ep_min, reconcile,
)

# 1. Exact supervaluation despite redacted data
age = withheld(source="ehr", field="age", reason_code="hipaa_safe_harbor", domain=Interval(65, 90))
assert (age >= 18) == known(True)      # All possible worlds >= 18
assert (0 * age) == known(0)            # Existent-opaque absorption
assert ep_min(50, age) == known(50)     # Exact minimum recovered

# 2. MNAR Bias Detection on HIPAA-redacted cohorts
cohort = [known(41.2)] * 80 + [age] * 15 + [inapplicable(source="ehr", field="age")] * 5
report = n_mean(cohort)
print(report.format_summary())
# naive_observed_only = 41.2 (outside bounds [44.958, 48.905]!) -> bias_detected = True

# 3. Multi-source reconciliation (generalized Belnap 4VL + domain intersection)
r = reconcile([
    withheld(source="replica_a", domain=Interval(10, 25)),
    withheld(source="replica_b", domain=Interval(25, 40)),
])
assert r == known(25.0)
```

### CLI

```bash
python -m nulltrace.cli summarize data.jsonl --field age --op mean
python -m nulltrace.cli diff-seq events.jsonl --start 1 --end 100 --horizon 95 --field seq_id
python -m nulltrace.cli reconcile observations.json
```

---

## Core Architecture

| Module | Responsibility | Key Primitives |
| :--- | :--- | :--- |
| [`modality.py`](src/nulltrace/modality.py) | 6-bit join-semilattice | `INAPPLICABLE`, `CONFIRMED_ABSENT`, `UNOBSERVED`, `WITHHELD`, `LOST`, `CONFLICTED` |
| [`domain.py`](src/nulltrace/domain.py) | Partial-knowledge constraints | `Interval`, `BoolDomain`, `ChoiceSet`, `Unconstrained` |
| [`provenance.py`](src/nulltrace/provenance.py) | Causal lineage | `Origin`, $O(1)$ persistent `TraceNode` DAG, $O(U)$ `TraceSummary` |
| [`value.py`](src/nulltrace/value.py) | Epistemic calculus | `Known`, `Neg`, supervaluation ops, `lift`, `reconcile` |
| [`aggregate.py`](src/nulltrace/aggregate.py) | Streaming bounds & bias | `n_sum`, `n_mean`, `n_min`, `n_max`, `n_count`, `n_count_true`, `n_any`, `n_all` |
| [`expect.py`](src/nulltrace/expect.py) | Absence materialization | `FieldExpectation`, `SequenceExpectation`, `HeartbeatExpectation`, `CausalPairExpectation` |
| [`codec.py`](src/nulltrace/codec.py) | Wire & binary codecs | Canonical JSON, HL7 FHIR `data-absent-reason`, 8-byte IEEE-754 `pack_nan` |

---

## Verified Benchmarks

Measured on Windows x64, Python 3.14.0 ([`benchmarks/run_benchmarks.py`](benchmarks/run_benchmarks.py)):

| Benchmark | Baseline | NullTrace |
| :--- | :--- | :--- |
| **Right-Censored MNAR Mean** (100 trials, $N=500$) | Naive `AVG` MAE = `12.51`; IEEE-754 = `0%` informative | `100%` true-mean containment; `100%` bias detection |
| **Mixed Inapplicable + MNAR** (100 trials, $N=500$) | Naive `AVG` MAE = `12.44`; drops `N/A` silently | `100%` containment; `100%` bias detection |
| **Heartbeat Classification** (200 ticks w/ blind spots) | Naive watchdog precision = `32.1%` (`53` false alerts) | `100%` precision, `100%` recall (`0` false alerts) |
| **Throughput** | — | `53.8k` binary arith ops/s · `158.8k` `n_mean` items/s · `617.1k` seq-diff/s |
| **Storage Footprint** | `192.5 B` per `Neg(Interval)` object | `8.08 B` per element in `array('d')` via `pack_nan` (**23.8× smaller**) |

---

## Honest Assessment of Originality & Limitations

**Prior art:** Extended missing codes (Stata `.a–.z`, HL7 FHIR `data-absent-reason`), Kleene/Belnap multi-valued logics, Imieliński–Lipski c-tables (1984), Green–Karvounarakis–Tannen provenance semirings (2007), R `NA_real_` NaN payloads, and interval arithmetic are established foundations.  
**NullTrace's contribution:** Synthesizing these into a zero-dependency, composable Python runtime that partitions a 6-bit modality semilattice into *existent-opaque* vs *non-existent* classes, couples interval/set bounds with $O(1)$ DAG provenance and $O(N)$ bias-detecting aggregators, and feeds structural/temporal expectation diffs directly into the value algebra.

**Known limitations:**
- **Interval dependency wrapping:** Correlated expressions like `x - x` on an opaque `Neg` evaluate via independent-variable interval subtraction (`[-w, +w]`) rather than symbolic cancellation.
- **Unbounded missingness:** `UNCONSTRAINED` opaque `Neg`s widen `n_sum`/`n_mean` bounds to `(-inf, +inf)`.
- **NaN payload scope:** `pack_nan`/`unpack_nan` is strictly an in-memory/binary buffer codec (`array('d')`); CPU arithmetic and JSON do not preserve NaN payloads.
- **Pure-Python throughput:** ~`54k` arith ops/s and ~`159k` `n_mean` items/s target analytics summaries, audits, and telemetry forensics rather than inner-loop numeric kernels.

## License

MIT — see [LICENSE](LICENSE).
