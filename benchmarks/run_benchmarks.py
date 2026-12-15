"""Reproducible benchmark suite for NullTrace."""

from __future__ import annotations

import array
import math
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nulltrace import (
    HeartbeatExpectation,
    Interval,
    Known,
    Modality,
    Neg,
    SequenceExpectation,
    inapplicable,
    known,
    n_mean,
    pack_nan,
    unpack_nan,
    withheld,
)


def bench_mnar_bias() -> dict[str, dict[str, float]]:
    rng = random.Random(42)
    results: dict[str, dict[str, float]] = {}

    for scenario in ("mcar", "right_censored_mnar", "mixed_inapplicable_mnar"):
        naive_errors: list[float] = []
        containment_hits = 0
        bias_flags = 0
        ieee_informative = 0
        trials = 100

        for _ in range(trials):
            true_vals: list[float] = []
            stream = []
            for _ in range(500):
                if scenario == "mixed_inapplicable_mnar" and rng.random() < 0.30:
                    stream.append(inapplicable(source="ehr", reason_code="not_eligible"))
                    continue
                x = rng.uniform(0.0, 100.0)
                true_vals.append(x)
                if scenario == "mcar":
                    if rng.random() < 0.20:
                        stream.append(withheld(source="s", reason_code="mcar", domain=Interval(0.0, 100.0)))
                    else:
                        stream.append(known(x))
                else:
                    if x > 75.0:
                        stream.append(withheld(source="s", reason_code="top_coded", domain=Interval(75.0, 100.0)))
                    else:
                        stream.append(known(x))

            true_mean = statistics.mean(true_vals)
            rep = n_mean(stream)
            assert rep.bounds is not None
            lo, hi = rep.bounds
            if lo - 1e-9 <= true_mean <= hi + 1e-9:
                containment_hits += 1
            if rep.bias_detected:
                bias_flags += 1
            if rep.observed_value is not None:
                naive_errors.append(abs(rep.observed_value - true_mean))
            # IEEE-754 baseline: any NaN collapses sum/mean to NaN
            if rep.missing_count == 0:
                ieee_informative += 1

        results[scenario] = {
            "trials": float(trials),
            "naive_mae": statistics.mean(naive_errors),
            "nulltrace_containment_rate": containment_hits / trials,
            "nulltrace_bias_detected_rate": bias_flags / trials,
            "ieee754_informative_rate": ieee_informative / trials,
        }
    return results


def bench_telemetry_classification() -> dict[str, float]:
    # 200 ticks [0..1990] step 10; active windows [0, 800] and [1100, 1750]; horizon=1750
    # Ticks in (800, 1100) are collector blind spots; >1750 are beyond horizon.
    # Inside active windows, 15% of ticks genuinely miss (CONFIRMED_ABSENT).
    rng = random.Random(7)
    active = ((0.0, 800.0), (1100.0, 1750.0))
    horizon = 1750.0
    exp = HeartbeatExpectation(
        start=0.0,
        end=1990.0,
        interval=10.0,
        tolerance=2.0,
        active_windows=active,
        horizon=horizon,
    )
    observed: list[float] = []
    truth: dict[float, str] = {}
    for k in range(200):
        t = k * 10.0
        in_active = (0.0 <= t <= 800.0) or (1100.0 <= t <= 1750.0)
        if t > horizon or not in_active:
            truth[t] = "unobserved"
        elif rng.random() < 0.15:
            truth[t] = "confirmed_absent"
        else:
            truth[t] = "present"
            observed.append(t + rng.uniform(-0.5, 0.5))

    materialized = dict(exp.materialize(observed))
    naive_tp = naive_fp = nt_tp = nt_fp = nt_fn = 0
    for t, label in truth.items():
        ev = materialized[t]
        nt_alert = isinstance(ev, Neg) and ev.modality == Modality.CONFIRMED_ABSENT
        naive_alert = isinstance(ev, Neg)  # naive watchdog alerts on ANY missing tick
        if label == "confirmed_absent":
            if naive_alert:
                naive_tp += 1
            if nt_alert:
                nt_tp += 1
            else:
                nt_fn += 1
        else:
            if naive_alert:
                naive_fp += 1
            if nt_alert:
                nt_fp += 1

    naive_prec = naive_tp / (naive_tp + naive_fp)
    nt_prec = nt_tp / (nt_tp + nt_fp) if (nt_tp + nt_fp) else 0.0
    nt_rec = nt_tp / (nt_tp + nt_fn) if (nt_tp + nt_fn) else 0.0
    return {
        "ticks": 200.0,
        "naive_precision": naive_prec,
        "naive_false_alerts": float(naive_fp),
        "nulltrace_precision": nt_prec,
        "nulltrace_recall": nt_rec,
        "nulltrace_false_alerts": float(nt_fp),
    }


def bench_throughput_and_memory() -> dict[str, float]:
    n = 100_000
    w = withheld(source="bench", field="x", reason_code="pii", domain=Interval(10.0, 50.0))
    k = known(5)

    t0 = time.perf_counter()
    acc = w
    for _ in range(n):
        acc = k + w
    dt_arith = time.perf_counter() - t0

    # Streaming n_mean over 100k mixed values
    items = [known(float(i % 100)) if (i % 5) else w for i in range(n)]
    t1 = time.perf_counter()
    rep = n_mean(items)
    dt_mean = time.perf_counter() - t1
    assert rep.eligible_count == n

    # Sequence expectation over 100k items (5% dropped)
    obs_seq = [i for i in range(n) if i % 20 != 3]
    seq_exp = SequenceExpectation(start=0, end=n - 1, horizon=n - 1)
    t2 = time.perf_counter()
    _ = seq_exp.materialize(obs_seq)
    dt_seq = time.perf_counter() - t2

    # IEEE-754 NaN codec pack/unpack throughput & memory
    t3 = time.perf_counter()
    packed = array.array("d", (pack_nan(Modality.WITHHELD, i) for i in range(n)))
    dt_pack = time.perf_counter() - t3

    t4 = time.perf_counter()
    _ = sum(1 for v in packed if unpack_nan(v) is not None)
    dt_unpack = time.perf_counter() - t4

    tracemalloc.start()
    neg_objs = [Neg(Modality.WITHHELD, Interval(10.0, 50.0)) for _ in range(10_000)]
    cur_obj, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del neg_objs

    tracemalloc.start()
    nan_arr = array.array("d", (pack_nan(Modality.WITHHELD, i) for i in range(10_000)))
    cur_nan, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del nan_arr

    return {
        "arith_ops_per_sec": n / dt_arith,
        "n_mean_items_per_sec": n / dt_mean,
        "seq_diff_items_per_sec": n / dt_seq,
        "nan_pack_per_sec": n / dt_pack,
        "nan_unpack_per_sec": n / dt_unpack,
        "bytes_per_neg_obj_with_interval": cur_obj / 10_000,
        "bytes_per_nan_codec_elem": cur_nan / 10_000,
    }


if __name__ == "__main__":
    print("=== MNAR & Censoring Bias Benchmark ===")
    for k, v in bench_mnar_bias().items():
        print(f"  {k}: {v}")
    print("=== Telemetry Negative-Space Classification ===")
    print(f"  {bench_telemetry_classification()}")
    print("=== Throughput & Memory ===")
    for k, v in bench_throughput_and_memory().items():
        print(f"  {k}: {v:,.2f}")
