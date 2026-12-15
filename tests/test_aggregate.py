import math
import random
import unittest

from nulltrace import (
    Interval,
    Known,
    Modality,
    Neg,
    confirmed_absent,
    inapplicable,
    known,
    lost,
    n_all,
    n_any,
    n_count,
    n_count_true,
    n_max,
    n_mean,
    n_min,
    n_sum,
    withheld,
)


class TestAggregate(unittest.TestCase):
    def test_hipaa_mnar_bias_detection(self) -> None:
        # 80 observed ages averaging 41.2, 15 HIPAA-redacted [65, 90], 5 inapplicable
        obs = [known(41.2) for _ in range(80)]
        redacted = [withheld(source="ehr", field="age", reason_code="hipaa_safe_harbor", domain=Interval(65, 90)) for _ in range(15)]
        na = [inapplicable(source="ehr", field="age", reason_code="org_entity") for _ in range(5)]

        rep = n_mean(obs + redacted + na)
        self.assertEqual(rep.total_count, 100)
        self.assertEqual(rep.eligible_count, 95)
        self.assertEqual(rep.observed_count, 80)
        self.assertEqual(rep.missing_count, 15)
        self.assertEqual(rep.inapplicable_count, 5)
        self.assertAlmostEqual(rep.observed_value, 41.2, places=6)
        assert rep.bounds is not None
        self.assertAlmostEqual(rep.bounds[0], (80 * 41.2 + 15 * 65) / 95, places=6)
        self.assertAlmostEqual(rep.bounds[1], (80 * 41.2 + 15 * 90) / 95, places=6)
        # Observed mean 41.2 lies strictly outside true interval [44.958, 48.905]!
        self.assertTrue(rep.bias_detected)
        self.assertEqual(rep.trace_summary.by_reason["hipaa_safe_harbor"], 15)

    def test_min_max_collapse_and_count_bools(self) -> None:
        vals = [known(5), known(20), withheld(source="s", domain=Interval(10, 50))]
        r_min = n_min(vals)
        self.assertEqual(r_min.result, Known(5))
        r_max = n_max(vals)
        self.assertIsInstance(r_max.result, Neg)
        self.assertEqual(r_max.bounds, (20.0, 50.0))

        preds = [known(True), known(False), lost(source="s"), inapplicable(source="s")]
        r_ct = n_count_true(preds)
        self.assertEqual(r_ct.bounds, (1.0, 2.0))
        self.assertEqual(n_any(preds).result, Known(True))
        self.assertEqual(n_all(preds).result, Known(False))
        self.assertIsInstance(n_all([known(True), lost(source="s")]).result, Neg)

        c_rep = n_count([known(1), confirmed_absent(source="s"), withheld(source="s")])
        self.assertEqual(c_rep.bounds, (1.0, 2.0))
        self.assertEqual(c_rep.confirmed_absent_count, 1)

    def test_confirmed_absent_as_zero_policy(self) -> None:
        vals = [known(10), confirmed_absent(source="s", field="clicks")]
        r_excl = n_mean(vals, confirmed_absent_as_zero=False)
        self.assertEqual(r_excl.result, Known(10.0))
        self.assertEqual(r_excl.confirmed_absent_count, 1)

        r_zero = n_mean(vals, confirmed_absent_as_zero=True)
        self.assertEqual(r_zero.result, Known(5.0))
        self.assertEqual(r_zero.eligible_count, 2)

    def test_randomized_aggregate_soundness(self) -> None:
        rng = random.Random(99)
        for _ in range(300):
            items = []
            concrete = []
            for _ in range(12):
                r = rng.random()
                if r < 0.15:
                    items.append(inapplicable(source="t"))
                elif r < 0.6:
                    v = rng.uniform(-20, 40)
                    items.append(known(v))
                    concrete.append(v)
                else:
                    lo = rng.uniform(-20, 10)
                    hi = lo + rng.uniform(0.1, 30)
                    items.append(Neg(Modality.WITHHELD, Interval(lo, hi)))
                    concrete.append(rng.uniform(lo, hi))

            if not concrete:
                continue
            for fn, true_val in (
                (n_sum, sum(concrete)),
                (n_mean, sum(concrete) / len(concrete)),
                (n_min, min(concrete)),
                (n_max, max(concrete)),
            ):
                rep = fn(items)
                assert rep.bounds is not None
                self.assertLessEqual(rep.bounds[0] - 1e-7, true_val)
                self.assertGreaterEqual(rep.bounds[1] + 1e-7, true_val)
