# NullTrace

**Negative Information Engineering for Python.**  
Ultra-lightweight, zero-dependency algebraic & provenance engine for information that is **absent, unknown, unobserved, withheld, lost, inapplicable, or conflicting**.

---

## Why NullTrace Exists (First Principles)

Conventional software systems assume **presence is structured and absence is flat**:

- SQL `NULL`, Python `None`, JSON `null`, Apache Arrow's 1-bit validity bitmap, and IEEE-754 `NaN` collapse *every* cause of non-presence into a single amnesic scalar.
- Aggregations either **silently drop** missing values (`SUM`, `AVG` — fabricating unbiased-looking estimates under MNAR/censoring/redaction) or **uniformly poison** results (`NaN` — erasing partial bounds and causal origin).
- Observability and event pipelines conflate **confirmed absence** (measured and verified absent), **collector blind spots** (unobserved), **inapplicability** (structurally undefined), and **pipeline loss** (dropped in transit).

**NullTrace reverses these assumptions.** Every absent or omitted element becomes a first-class **`Neg`** carrying three orthogonal components:

1. **Epistemic Modality (`Modality`, 6-bit join-semilattice):**
   - *Existent-opaque*: `UNOBSERVED`, `WITHHELD`, `LOST`, `CONFLICTED` (a domain value exists; possible-worlds supervaluation applies).
   - *Non-existent*: `INAPPLICABLE`, `CONFIRMED_ABSENT` (no domain realization exists; excluded from naive coercions unless explicitly mapped).
2. **Partial Constraint Domain (`Domain`):**
   - `Interval[lo, hi]` (closed real/integer intervals, including one-sided bounds like `[65, +inf)`), `BoolDomain`, `ChoiceSet`, or `Unconstrained`.
3. **Causal Provenance (`TraceNode` & `TraceSummary`):**
   - Persistent, immutable $O(1)$-construction DAG nodes with cycle/diamond-safe `roots()` and `O(unique causes)` streaming attribution for aggregations.

---

## Key Capabilities

- **Sound Possible-Worlds Supervaluation & Interval Collapse:**
  - `0 * withheld(domain=Interval(10, 50))` -> `Known(0)`
  - `0 * inapplicable()` -> stays `Neg(INAPPLICABLE)` (never fabricates zero!)
  - `ep_min(5, withheld(domain=Interval(10, 50)))` -> `Known(5)`
  - `withheld(domain=Interval(65, 90)) >= 18` -> `Known(True)`
  - `Known(True) | unobserved()` -> `Known(True)` (Kleene short-circuiting)
  - `Known(0) / withheld(domain=Interval(0, 10))` -> stays `Neg` flagged `possible_zero_division`
- **MNAR Bias Detection & Bounded Aggregations (`n_sum`, `n_mean`, `n_min`, `n_max`, `n_count`, `n_count_true`, `n_any`, `n_all`):**
  - Computes exact feasible intervals across all possible worlds alongside the naive observed-only baseline and flags `bias_detected=True` whenever the naive average falls outside `[lo, hi]`.
- **Structural, Temporal & Causal Absence Materialization:**
  - `FieldExpectation`, `SequenceExpectation`, `HeartbeatExpectation`, and `CausalPairExpectation` turn omitted fields, sequence gaps, missed heartbeats, and timed-out request-reply pairs into typed `Neg` traces.
- **Reconciliation (`reconcile`):**
  - Generalizes Belnap 4-valued logic with interval/choice-set intersection: agreeing observations resolve ignorance, while contradicting values or disjoint bounds automatically upgrade to `Modality.CONFLICTED`.
- **Interoperability Codecs (`codec.py`) & CLI (`nulltrace`):**
  - Lossless canonical JSON (`{"$neg": ...}`), bidirectional HL7 FHIR `data-absent-reason` mapping, and an 8-byte IEEE-754 quiet NaN 51-bit payload codec (`pack_nan` / `unpack_nan`) for dense `array('d')` buffers.

---

## Quickstart

Zero external dependencies (`Python >= 3.11`).

```python
from nulltrace import (
    Interval, known, withheld, inapplicable,
    n_mean, ep_min, reconcile,
)

# 1. Exact resolution despite redacted data
age = withheld(source="ehr", field="age", reason_code="hipaa_safe_harbor", domain=Interval(65, 90))
assert (age >= 18) == known(True)
assert (0 * age) == known(0)
assert ep_min(50, age) == known(50)

# 2. MNAR Bias Detection on HIPAA-redacted cohorts
cohort = [known(41.2)] * 80 + [age] * 15 + [inapplicable(source="ehr", field="age")] * 5
report = n_mean(cohort)
print(report.format_summary())
# naive_observed_only = 41.2 (outside bounds [44.958, 48.905]!) -> bias_detected = True

# 3. Multi-source reconciliation with constraint narrowing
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

## Verified Benchmarks

Measured on Windows x64, Python 3.14.0 (`python benchmarks/run_benchmarks.py`):

| Benchmark | Baseline | NullTrace |
| :--- | :--- | :--- |
| **Right-Censored MNAR Mean** (100 trials, $N=500$) | Naive `AVG` MAE = `12.51`; IEEE-754 = `0%` informative | `100%` true-mean containment; `100%` bias detection |
| **Mixed Inapplicable + MNAR** (100 trials, $N=500$) | Naive `AVG` MAE = `12.44`; drops `N/A` silently | `100%` containment; `100%` bias detection |
| **Heartbeat Classification** (200 ticks w/ blind spots) | Naive watchdog precision = `32.1%` (`53` false alerts) | `100%` precision, `100%` recall (`0` false alerts) |
| **Throughput** | — | `53.8k` binary arith ops/s; `158.8k` `n_mean` items/s; `617.1k` seq-diff items/s |
| **Storage Footprint** | `192.5 B` per `Neg` object w/ `Interval` | `8.08 B` per element in `array('d')` via `pack_nan` (**23.8× smaller**) |

See [docs/SPECIFICATION.md](docs/SPECIFICATION.md) and [docs/BENCHMARKS.md](docs/BENCHMARKS.md) for full details.

---

## Honest Assessment of Originality & Limitations

**What is established prior art:**
- Extended missing codes exist in Stata (`.a`–`.z`) and HL7 FHIR (`data-absent-reason`).
- Multi-valued and incomplete-data logics go back to Kleene (3VL), Belnap (4VL), Imieliński–Lipski c-tables (1984), and Green–Karvounarakis–Tannen provenance semirings (2007).
- IEEE-754 NaN payload tagging is used by R (`NA_real_`) and NaN-boxing VMs.
- Interval arithmetic is standard in verified computing and query optimizers (e.g., DataFusion).

**What NullTrace contributes:**
NullTrace synthesizes these usually siloed mechanisms into a **single zero-dependency, composable algebraic & expectation-diffing runtime**: (1) partitioning a 6-bit modality semilattice into *existent-opaque* vs *non-existent* classes so supervaluation never fabricates zeros for `INAPPLICABLE` or `CONFIRMED_ABSENT`; (2) coupling interval/set bounds, $O(1)$ DAG provenance, and $O(N)$ streaming bias-detecting aggregators; and (3) unifying structural/temporal absence materialization (`Field`, `Sequence`, `Heartbeat`, `CausalPair`) directly with the value algebra.

**Known Limitations:**
- **Dependency over-approximation (interval wrapping):** Like standard interval arithmetic without symbolic variable tracking, correlated expressions such as `x - x` for an opaque `Neg` `x` return `[-w, +w]` rather than `Known(0)`.
- **Unbounded missingness:** When `Neg` values carry `UNCONSTRAINED` domains, `n_sum`/`n_mean` honestly widen to `(-inf, +inf)` and cannot narrow bounds without domain constraints.
- **NaN payload fragility:** `pack_nan` / `unpack_nan` is strictly a compact storage/buffer codec (`array('d')`); CPU floating-point arithmetic and JSON serialization do not preserve NaN payloads.
- **Python object speed:** Pure-Python scalar operations (~54k arith ops/s, ~159k `n_mean` items/s) suit analytics summaries, audit logs, and telemetry forensics, not inner-loop numeric kernels over tens of millions of floats per second.

## License

MIT — see [LICENSE](LICENSE).
