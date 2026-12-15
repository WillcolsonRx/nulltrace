import math
import unittest

from nulltrace import BoolDomain, ChoiceSet, Interval, Modality


class TestModalityAndDomain(unittest.TestCase):
    def test_modality_semilattice_laws(self) -> None:
        atoms = [
            Modality.INAPPLICABLE,
            Modality.CONFIRMED_ABSENT,
            Modality.UNOBSERVED,
            Modality.WITHHELD,
            Modality.LOST,
            Modality.CONFLICTED,
        ]
        for a in atoms:
            self.assertTrue(a.is_atomic)
            self.assertEqual(a.combine(a), a)
            for b in atoms:
                self.assertEqual(a.combine(b), b.combine(a))
                for c in atoms:
                    self.assertEqual(a.combine(b).combine(c), a.combine(b.combine(c)))

        self.assertTrue(Modality.WITHHELD.is_existent_opaque)
        self.assertTrue((Modality.WITHHELD | Modality.LOST).is_existent_opaque)
        self.assertFalse(Modality.INAPPLICABLE.is_existent_opaque)
        self.assertFalse((Modality.WITHHELD | Modality.INAPPLICABLE).is_existent_opaque)
        self.assertTrue(Modality.CONFIRMED_ABSENT.is_non_existent)

        m = Modality.WITHHELD | Modality.LOST
        self.assertEqual(Modality.from_names(m.to_names()), m)

    def test_interval_arithmetic_and_infinities(self) -> None:
        a = Interval(2, 5)
        b = Interval(-3, 4)
        self.assertEqual(a.add(b), Interval(-1, 9))
        self.assertEqual(a.sub(b), Interval(-2, 8))
        self.assertEqual(a.mul(b), Interval(-15, 20))

        zero = Interval.point(0)
        unbounded = Interval.unbounded()
        self.assertEqual(zero.mul(unbounded), Interval(0.0, 0.0))
        self.assertEqual(unbounded.mul(zero), Interval(0.0, 0.0))

        pos = Interval(2, 4)
        q, may_zero = Interval(8, 16).div(pos)
        self.assertFalse(may_zero)
        self.assertEqual(q, Interval(2.0, 8.0))

        neg_iv = Interval(-4, -2)
        q2, may_zero2 = Interval(8, 16).div(neg_iv)
        self.assertFalse(may_zero2)
        self.assertEqual(q2, Interval(-8.0, -2.0))

        q3, may_zero3 = Interval(1, 2).div(Interval(0, 5))
        self.assertTrue(may_zero3)
        self.assertEqual(q3, Interval(0.2, math.inf))

    def test_interval_integer_and_comparisons(self) -> None:
        iv = Interval(1.2, 4.8, integer_only=True)
        self.assertEqual(iv, Interval(2, 4, integer_only=True))
        self.assertTrue(iv.contains(3))
        self.assertFalse(iv.contains(3.5))

        self.assertIs(Interval(1, 5).cmp_lt(Interval(6, 10)), True)
        self.assertIs(Interval(6, 10).cmp_lt(Interval(1, 5)), False)
        self.assertIsNone(Interval(1, 7).cmp_lt(Interval(5, 10)))

    def test_choice_set_and_bool_domain(self) -> None:
        cs = ChoiceSet(one_of=["admin", "editor", "viewer"], excluded=["viewer"])
        self.assertTrue(cs.contains("admin"))
        self.assertFalse(cs.contains("viewer"))
        self.assertIs(cs.cmp_eq("viewer"), False)
        self.assertIsNone(cs.cmp_eq("admin"))

        narrowed = cs.intersect(ChoiceSet(one_of=["admin", "guest"]))
        assert narrowed is not None
        self.assertTrue(narrowed.is_singleton)
        self.assertEqual(narrowed.singleton_value(), "admin")

        bd = BoolDomain(True, True)
        self.assertEqual(bd.and_with(BoolDomain(False, True)), BoolDomain(False, True))
        self.assertEqual(bd.or_with(BoolDomain(True, False)), BoolDomain(True, False))
