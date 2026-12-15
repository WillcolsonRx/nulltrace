import math
import unittest

from nulltrace import (
    ChoiceSet,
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
    n_mean,
    n_min,
    n_sum,
    reconcile,
    unobserved,
    withheld,
)


class TestAdversarial(unittest.TestCase):
    def test_zero_divided_by_interval_containing_zero_does_not_collapse(self) -> None:
        denom = withheld(source="s", domain=Interval(0, 10))
        res = known(0) / denom
        self.assertIsInstance(res, Neg)
        assert isinstance(res, Neg)
        self.assertEqual(res.trace.note, "possible_zero_division")

        # Whereas strictly positive denominator DOES collapse 0 / x -> Known(0)
        denom_pos = withheld(source="s", domain=Interval(1, 10))
        self.assertEqual(known(0) / denom_pos, Known(0.0))

    def test_division_by_known_zero_raises(self) -> None:
        with self.assertRaises(ZeroDivisionError):
            _ = known(5) / known(0)
        with self.assertRaises(ZeroDivisionError):
            _ = withheld(source="s", domain=Interval(1, 5)) / known(0)

    def test_bool_is_not_numeric(self) -> None:
        with self.assertRaises(TypeError):
            _ = known(True) + known(1)
        with self.assertRaises(TypeError):
            _ = known(True) + withheld(source="s", domain=Interval(0, 1))
        with self.assertRaises(TypeError):
            n_sum([known(True)])

    def test_reconcile_edge_cases(self) -> None:
        # Agreeing known beats unobserved
        self.assertEqual(reconcile([unobserved(), known(42), known(42)]), Known(42))
        # Disagreeing knowns -> CONFLICTED with tight Interval
        c1 = reconcile([known(10), known(25)])
        self.assertIsInstance(c1, Neg)
        assert isinstance(c1, Neg)
        self.assertEqual(c1.modality, Modality.CONFLICTED)
        self.assertEqual(c1.domain, Interval(10, 25))

        # Known outside withheld interval -> CONFLICTED!
        c2 = reconcile([known(5), withheld(source="b", domain=Interval(10, 20))])
        self.assertIsInstance(c2, Neg)
        assert isinstance(c2, Neg)
        self.assertEqual(c2.modality, Modality.CONFLICTED)

        # Disjoint opaque intervals -> CONFLICTED!
        c3 = reconcile([withheld(domain=Interval(1, 5)), lost(domain=Interval(10, 20))])
        self.assertIsInstance(c3, Neg)
        assert isinstance(c3, Neg)
        self.assertIn(Modality.CONFLICTED, c3.modality)
        self.assertEqual(c3.domain, Interval(1, 20))

        # Intersecting at single point -> resolves to Known!
        c4 = reconcile([withheld(domain=Interval(1, 10)), lost(domain=Interval(10, 20))])
        self.assertEqual(c4, Known(10.0))

        # ChoiceSet conflict vs narrowing
        c5 = reconcile([withheld(domain=ChoiceSet(["a", "b"])), lost(domain=ChoiceSet(["b", "c"]))])
        self.assertEqual(c5, Known("b"))

        # Existence conflict: Known vs CONFIRMED_ABSENT
        c6 = reconcile([known(1), confirmed_absent()])
        self.assertIsInstance(c6, Neg)
        assert isinstance(c6, Neg)
        self.assertIn(Modality.CONFLICTED, c6.modality)
        self.assertIn(Modality.CONFIRMED_ABSENT, c6.modality)

    def test_empty_and_all_inapplicable_aggregates(self) -> None:
        for fn in (n_sum, n_mean, n_min, n_any, n_all):
            rep_empty = fn([])
            self.assertEqual(rep_empty.eligible_count, 0)
            self.assertIsInstance(rep_empty.result, Neg)

            rep_na = fn([inapplicable(), inapplicable()])
            self.assertEqual(rep_na.eligible_count, 0)
            self.assertEqual(rep_na.inapplicable_count, 2)
            assert isinstance(rep_na.result, Neg)
            self.assertEqual(rep_na.result.modality, Modality.INAPPLICABLE)

        self.assertEqual(n_count([]).result, Known(0))
