import unittest

from nulltrace import Modality, Origin, TraceNode, TraceSummary, lost, withheld


class TestProvenance(unittest.TestCase):
    def test_diamond_dag_deduplication(self) -> None:
        a = withheld(source="vault", field="ssn", reason_code="pii")
        b = a + a
        c = b * b
        assert a.is_absent and b.is_absent and c.is_absent
        roots = c.trace.roots()
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].origin, Origin("vault", field="ssn", reason_code="pii"))

    def test_deep_chain_iterative_traversal(self) -> None:
        acc = lost(source="stream", field="x", reason_code="packet_drop")
        for _ in range(1500):
            acc = acc + 1
        assert acc.is_absent
        roots = acc.trace.roots()
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0].origin.reason_code, "packet_drop")

    def test_trace_summary_counts(self) -> None:
        s = TraceSummary()
        s.record_present()
        w = withheld(source="ehr", field="age", reason_code="hipaa")
        l = lost(source="iot", field="temp", reason_code="timeout")
        assert w.is_absent and l.is_absent
        s.record_absent(w.modality, w.trace)
        s.record_absent(l.modality, l.trace)
        self.assertEqual(s.total_count, 3)
        self.assertEqual(s.present_count, 1)
        self.assertEqual(s.by_modality[Modality.WITHHELD], 1)
        self.assertEqual(s.by_modality[Modality.LOST], 1)
        self.assertEqual(s.by_reason["hipaa"], 1)
        self.assertEqual(s.by_reason["timeout"], 1)
