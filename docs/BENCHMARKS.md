# NullTrace Benchmarks

Reproduce on any Python >= 3.11 environment:

```bash
python benchmarks/run_benchmarks.py
```

## Environment

- **OS:** Windows (x86_64)
- **Python:** 3.14.0 (stdlib only, 0 external dependencies)

## Measured Results

### 1. MNAR & Censoring Bias Detection (100 trials x 500 records)

| Scenario | Naive Null-Drop MAE | IEEE-754 Informative Rate | NullTrace Containment | NullTrace Bias Flagged |
| :--- | :---: | :---: | :---: | :---: |
| `mcar` (20% random missing in `[0, 100]`) | `0.57` | `0.0%` | `100.0%` | `0.0%` |
| `right_censored_mnar` (`x > 75` withheld `[75, 100]`) | `12.51` | `0.0%` | `100.0%` | `100.0%` |
| `mixed_inapplicable_mnar` (30% `N/A` + censored `>75`) | `12.44` | `0.0%` | `100.0%` | `100.0%` |

### 2. Telemetry Negative-Space Classification (200 ticks, blind spots + horizon cutoff)

- **Naive watchdog** (alerts on any absent tick): Precision = `32.1%` (`53` false alerts).
- **NullTrace `HeartbeatExpectation`**: Precision = `100.0%`, Recall = `100.0%`, False Alerts = `0`.

### 3. Throughput & Memory Footprint

- Binary epistemic arithmetic (`Known + Neg`): `53,839 ops/s`
- Streaming `n_mean` over 100,000 mixed items: `158,807 items/s`
- `SequenceExpectation` materialization over 100,000 IDs: `617,076 items/s`
- IEEE-754 `pack_nan` / `unpack_nan`: `562,776` pack/s, `530,768` unpack/s
- Memory per `Neg(Interval)` Python object: `192.51 B` vs `array('d')` w/ `pack_nan`: `8.08 B` (**23.8× reduction**).
