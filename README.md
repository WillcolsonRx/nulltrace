<div align="center">

<img src="assets/hero.svg" alt="NullTrace - Negative Information Engineering for Python" width="920"/>

<br/><br/>

[![Python](https://img.shields.io/badge/Python-%3E%3D%203.11-38bdf8?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/Version-0.1.0-f59e0b?style=for-the-badge)](pyproject.toml)
[![Dependencies](https://img.shields.io/badge/Dependencies-Zero%20Stdlib%20Only-34d399?style=for-the-badge)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)](LICENSE)

<h3>Stop collapsing absent, withheld, lost, and inapplicable data into a flat <code>None</code> or <code>NaN</code>.<br/>NullTrace turns every missing value into a typed, provenance-tracked epistemic object.</h3>

<p>
  <a href="#30-second-demo">Live Demo</a> &bull;
  <a href="#why-nulltrace">Architecture</a> &bull;
  <a href="#quick-start">Quick Start</a> &bull;
  <a href="#cli-reference">CLI Reference</a> &bull;
  <a href="#verified-benchmarks">Benchmarks</a> &bull;
  <a href="#honest-assessment--limitations">Limitations</a>
</p>

</div>

---

NullTrace is a zero-dependency Python (`>= 3.11`) algebraic and provenance engine for **Negative Information Engineering**. Every omitted, redacted, unobserved, lost, inapplicable, or conflicting element becomes a first-class `Neg(Modality, Domain, TraceNode)` &mdash; enabling sound possible-worlds evaluation, MNAR bias detection, and telemetry forensics without fabricating zeros or erasing causal origin.

<div align="center">
  <table>
    <tr>
      <td width="50%" valign="top">
        <h4>&#129518; 6-Bit Modality Join-Semilattice</h4>
        Distinguishes <strong>Existent-Opaque</strong> states (<code>UNOBSERVED</code>, <code>WITHHELD</code>, <code>LOST</code>, <code>CONFLICTED</code>) from <strong>Non-Existent</strong> states (<code>INAPPLICABLE</code>, <code>CONFIRMED_ABSENT</code>) so <code>0 * inapplicable()</code> never fabricates <code>0</code>.
      </td>
      <td width="50%" valign="top">
        <h4>&#9889; Sound Possible-Worlds Collapse</h4>
        Propagates <code>Interval[lo, hi]</code>, <code>BoolDomain</code>, and <code>ChoiceSet</code> constraints: resolves <code>age[65,90] &gt;= 18</code> to <code>Known(True)</code>, <code>0 * withheld([10,50])</code> to <code>Known(0)</code>, and guards potential zero division.
      </td>
    </tr>
    <tr>
      <td width="50%" valign="top">
        <h4>&#128269; MNAR Bias Guard &amp; O(1) DAG Trace</h4>
        Streaming aggregators (<code>n_mean</code>, <code>n_sum</code>, <code>n_min</code>, <code>n_max</code>) compute exact feasible bounds alongside naive observed-only estimates and flag <code>bias_detected=True</code> under censoring.
      </td>
      <td width="50%" valign="top">
        <h4>&#128230; Expectations, FHIR &amp; 8-Byte NaN Codec</h4>
        Materializes omitted fields, sequence gaps, missed heartbeats, and request-reply timeouts into typed <code>Neg</code> traces; exports canonical JSON, HL7 FHIR absent reasons, and 51-bit tagged NaNs.
      </td>
    </tr>
  </table>
</div>

---

## 30-Second Demo

Watch NullTrace resolve constrained arithmetic, refuse to fabricate zero on `INAPPLICABLE`, narrow ignorance via `reconcile()`, flag MNAR bias, and eliminate false telemetry alerts:

<p align="center">
  <img src="assets/demo.gif" alt="Animated NullTrace supervaluation, MNAR bias detection, and telemetry watchdog demo" width="880"/>
</p>

---

## Why NullTrace?

Conventional systems assume **presence is structured and absence is flat**. SQL `NULL`, Python `None`, JSON `null`, Apache Arrow's 1-bit validity bitmap, and IEEE-754 `NaN` erase *why* something is missing &mdash; causing `AVG` to silently bias under MNAR/HIPAA redaction and `NaN` to discard valid bounds:

<p align="center">
  <img src="assets/architecture.svg" alt="Animated NullTrace expectation materialization, 6-bit modality, supervaluation, and codec pipeline" width="900"/>
</p>

### How It Compares

| Capability | **NullTrace** | SQL `NULL` / `None` | IEEE-754 `NaN` | Pandas `NA` / Arrow Bitmap |
| --- | :---: | :---: | :---: | :---: |
| **Distinguishes cause of absence** | **6-bit Modality** | No (1 bit) | No (opaque) | No (1 bit) |
| **Preserves partial bounds (`Interval`, `ChoiceSet`)** | **Yes** | No | No | No |
| **Sound collapse (`0 * [10,50]` &rarr; `0`, `0 * N/A` &rarr; `N/A`)** | **Yes** | Silent drop / `NULL` | Always `NaN` | Always `NA` |
| **Automatic MNAR bias detection (`n_mean`, `n_sum`)** | **Yes** | No | No | No |
| **Causal DAG provenance (`TraceNode`)** | **Yes ($O(1)$ build)** | No | No | No |

---

## Quick Start

Zero external dependencies (`Python >= 3.11`).

```bash
git clone https://github.com/WillcolsonRx/nulltrace.git
cd nulltrace
pip install -e .
```

```python
from nulltrace import (
    Interval, known, withheld, inapplicable,
    n_mean, ep_min, reconcile,
)

# 1. Exact resolution despite HIPAA-redacted age
age = withheld(source="ehr", field="age", reason_code="hipaa_safe_harbor", domain=Interval(65, 90))
assert (age >= 18) == known(True)
assert (0 * age) == known(0)
assert ep_min(50, age) == known(50)

# 0 * INAPPLICABLE stays Neg(INAPPLICABLE) — never fabricates zero
assert (0 * inapplicable(source="ehr", field="age")).is_absent

# 2. MNAR Bias Detection on redacted cohorts
cohort = [known(41.2)] * 80 + [age] * 15 + [inapplicable(source="ehr", field="age")] * 5
report = n_mean(cohort)
print(report.format_summary())
# naive_observed_only = 41.2 (outside bounds [44.958, 48.905]!) -> bias_detected = True

# 3. Multi-source reconciliation via interval intersection
assert reconcile([
    withheld(source="replica_a", domain=Interval(10, 25)),
    withheld(source="replica_b", domain=Interval(25, 40)),
]) == known(25.0)
```

---

## CLI Reference

Available via `nulltrace` (when installed) or `python -m nulltrace.cli`:

| Command | Purpose | Example |
| --- | --- | --- |
| `summarize` | Aggregate a JSONL field (`mean`, `sum`, `min`, `max`, `count`) with bounds &amp; bias guard | `python -m nulltrace.cli summarize data.jsonl --field age --op mean` |
| `diff-seq` | Materialize integer sequence gaps up to `--horizon` into typed `Neg` traces | `python -m nulltrace.cli diff-seq events.jsonl --start 1 --end 100 --horizon 95 --field seq_id` |
| `reconcile` | Reconcile a JSON array of `EpistemicValue` observations (supports `--json`) | `python -m nulltrace.cli reconcile observations.json --json` |

<details>
<summary><b>6-bit Modality Semilattice, Expectations &amp; Interop Codecs</b></summary>

- **Modalities (`src/nulltrace/modality.py`):** Non-existent (`INAPPLICABLE = 0x01`, `CONFIRMED_ABSENT = 0x02`) and Existent-opaque (`UNOBSERVED = 0x04`, `WITHHELD = 0x08`, `LOST = 0x10`, `CONFLICTED = 0x20`), combined by bitwise OR.
- **Expectation Materializers (`src/nulltrace/expect.py`):** `FieldExpectation`, `SequenceExpectation`, `HeartbeatExpectation`, and `CausalPairExpectation` convert omitted schema fields, sequence gaps, telemetry blind spots, and timed-out RPC pairs into typed `Neg` traces.
- **Codecs (`src/nulltrace/codec.py`):** Lossless canonical JSON (`{"$neg": ...}`), bidirectional HL7 FHIR `data-absent-reason` mapping, and 64-bit IEEE-754 quiet NaN payload tagging (`pack_nan` / `unpack_nan`) for dense `array('d')` buffers.

See [docs/SPECIFICATION.md](docs/SPECIFICATION.md) for the complete formal specification.

</details>

---

## Verified Benchmarks

Measured on Windows `x86_64`, Python `3.14.0` (`python benchmarks/run_benchmarks.py` &mdash; stdlib only):

| Benchmark | Baseline | NullTrace |
| --- | :--- | --- |
| **Right-Censored MNAR Mean** (100 trials, `N=500`) | Naive `AVG` MAE = `12.51`; IEEE-754 = `0%` informative | **`100%`** true-mean containment; **`100%`** bias detection |
| **Mixed Inapplicable + MNAR** (100 trials, `N=500`) | Naive `AVG` MAE = `12.44`; drops `N/A` silently | **`100%`** containment; **`100%`** bias detection |
| **Heartbeat Classification** (`200` ticks w/ blind spots) | Naive watchdog precision = `32.1%` (`53` false alerts) | **`100%`** precision, **`100%`** recall (`0` false alerts) |
| **Pure-Python Throughput** | &mdash; | `100.4k` arith ops/s; `252.3k` `n_mean`/s; `1.19M` seq-diff/s |
| **Compact Storage Footprint** | `192.51 B` per `Neg(Interval)` object | **`8.08 B`** per `array('d')` element via `pack_nan` (**23.8&times; smaller**) |

Run all `28` unit tests across `7` test modules:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) for full methodology.

---

## Honest Assessment &amp; Limitations

- **What is prior art vs. NullTrace's contribution:** Extended missing codes (Stata, HL7 FHIR), multi-valued / incomplete-data logics (Kleene, Belnap, c-tables), provenance semirings, NaN-boxing, and interval arithmetic are established individually; NullTrace unifies them into a single zero-dependency runtime that partitions existent-opaque vs. non-existent modalities, couples $O(1)$ DAG provenance with streaming MNAR bias detection, and integrates expectation-diffing directly with the value algebra.
- **Known limitations:**
  - *Dependency over-approximation (interval wrapping):* Correlated expressions such as `x - x` on an opaque `Neg` `x` widen to `[-w, +w]` rather than collapsing to `Known(0)`.
  - *Unbounded missingness:* `Neg` values with `UNCONSTRAINED` domains widen `n_sum`/`n_mean` bounds to `(-inf, +inf)`.
  - *NaN payload fragility:* `pack_nan` / `unpack_nan` is strictly a compact `array('d')` storage codec; CPU floating-point arithmetic and JSON do not preserve NaN payloads.
  - *Pure-Python scalar overhead:* Suited for analytics summaries, audit trails, and telemetry forensics rather than tight numeric loops over tens of millions of floats/sec.

---

## License

Licensed under the [MIT License](LICENSE).
