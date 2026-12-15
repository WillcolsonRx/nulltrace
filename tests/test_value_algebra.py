import math
import random
import unittest

from nulltrace import (
    AbsentValueError,
    ChoiceSet,
    Interval,
    Known,
    Modality,
    Neg,
    confirmed_absent,
    ep_max,
    ep_min,
    inapplicable,
    known,
    lost,
    unobserved,
    withheld,
)


class TestValueAlgebra(unittest.TestCase):
    def test_known_and_neg_guards(self) -> None:
        with self.assertRaises(TypeError):
            Known(None)
        with self.assertRaises(ValueError):
            Known(float("nan"))
        with self.assertRaises(TypeError):
            Known(Known(1))

        x = withheld(source="hr", field="salary", reason_code="pii")
        self.assertTrue(x.is_absent)
        self.assertFalse(x.is_present)
        with self.assertRaises(AbsentValueError) as ctx:
            x.unwrap()
        self.assertEqual(ctx.exception.neg, x)
        with self.assertRaises(TypeError):
            bool(x)

    def test_supervaluation_and_modality_distinctions(self) -> None:
        w = withheld(source="s", field="x", domain=Interval(10, 50))
        self.assertEqual(0 * w, Known(0))
        self.assertEqual(w * 0, Known(0))
        self.assertEqual(0 * unobserved(source="s", field="u"), Known(0))

        # Non-existent modalities must NOT silently become 0 under multiplication
        na = inapplicable(source="s", field="na")
        ca = confirmed_absent(source="s", field="ca")
        r_na = 0 * na
        r_ca = 0 * ca
        self.assertIsInstance(r_na, Neg)
        self.assertIsInstance(r_ca, Neg)
        self.assertEqual(r_na.modality, Modality.INAPPLICABLE)
        self.assertEqual(r_ca.modality, Modality.CONFIRMED_ABSENT)

        # Min/Max collapse
        self.assertEqual(ep_min(5, w), Known(5))
        self.assertEqual(ep_max(100, w), Known(100))

        # Comparisons with bounds
        self.assertEqual(w > 5, Known(True))
        self.assertEqual(w < 10, Known(False))
        indet = w > 25
        self.assertIsInstance(indet, Neg)

        # ChoiceSet equality
        role = withheld(source="auth", field="role", domain=ChoiceSet(["admin", "editor"]))
        self.assertEqual(role.eq("viewer"), Known(False))
        self.assertEqual(role.ne("viewer"), Known(True))
        self.assertIsInstance(role.eq("admin"), Neg)

        # Kleene boolean absorption
        self.assertEqual(Known(True) | unobserved(source="s"), Known(True))
        self.assertEqual(Known(False) & lost(source="s"), Known(False))
        self.assertIsInstance(Known(True) | na, Neg)

    def test_coalesce_selective(self) -> None:
        ca = confirmed_absent(source="probe", field="hits")
        w = withheld(source="hr", field="bonus")
        self.assertEqual(ca.coalesce(0, on=Modality.CONFIRMED_ABSENT), Known(0))
        self.assertEqual(w.coalesce(0, on=Modality.CONFIRMED_ABSENT), w)

    def test_monte_carlo_possible_worlds_soundness(self) -> None:
        rng = random.Random(20261215)
        for _ in range(500):
            vals = []
            realizations = []
            for idx in range(4):
                if rng.random() < 0.4:
                    v = rng.uniform(-50, 50)
                    vals.append(known(v))
                    realizations.append(v)
                else:
                    lo = rng.uniform(-50, 20)
                    hi = lo + rng.uniform(0.5, 40)
                    mod = rng.choice([Modality.UNOBSERVED, Modality.WITHHELD, Modality.LOST])
                    ev = Neg(mod, Interval(lo, hi))
                    vals.append(ev)
                    realizations.append(rng.uniform(lo, hi))

            # Expression: (a + b) * c - min(d, 10)
            res_ev = (vals[0] + vals[1]) * vals[2] - ep_min(vals[3], 10)
            concrete = (realizations[0] + realizations[1]) * realizations[2] - min(realizations[3], 10)
            if isinstance(res_ev, Known):
                self.assertAlmostEqual(res_ev.value, concrete, places=6)
            else:
                assert isinstance(res_ev.domain, Interval)
                self.assertLessEqual(res_ev.domain.lo - 1e-7, concrete)
                self.assertGreaterEqual(res_ev.domain.hi + 1e-7, concrete)
