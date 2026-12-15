import math
import unittest

from nulltrace import (
    CausalPairExpectation,
    EpistemicRecord,
    FieldExpectation,
    HeartbeatExpectation,
    Interval,
    Known,
    Modality,
    Neg,
    SequenceExpectation,
    n_mean,
)


class TestExpectations(unittest.TestCase):
    def test_field_expectations_and_record(self) -> None:
        exps = [
            FieldExpectation("patient_type"),
            FieldExpectation(
                "pregnancy_weeks",
                required_when=lambda r: r.get("sex") == "F",
                domain=Interval(1, 42, integer_only=True),
            ),
            FieldExpectation(
                "ssn_last4",
                redacted_when=lambda r: r.get("consent") is False,
                missing_modality=Modality.UNOBSERVED,
            ),
        ]
        raw = {"patient_type": "outpatient", "sex": "M", "pregnancy_weeks": None, "consent": False}
        rec = EpistemicRecord.from_expectations(raw, exps, source="ehr")
        self.assertEqual(rec["patient_type"], Known("outpatient"))
        self.assertEqual(rec["pregnancy_weeks"].modality, Modality.INAPPLICABLE)  # type: ignore[union-attr]
        self.assertEqual(rec["ssn_last4"].modality, Modality.WITHHELD)  # type: ignore[union-attr]
        # pregnancy_weeks is INAPPLICABLE so excluded from completeness denominator:
        # patient_type (Known), sex (Known), consent (Known), ssn_last4 (WITHHELD) -> 3/4
        self.assertAlmostEqual(rec.completeness(exclude_inapplicable=True), 0.75)

    def test_sequence_expectation(self) -> None:
        exp = SequenceExpectation(start=1, end=6, horizon=5, source="kafka")
        mat = exp.materialize([1, 2, 4])
        self.assertEqual(mat[1], Known(1))
        self.assertEqual(mat[3].modality, Modality.LOST)  # type: ignore[union-attr]
        self.assertEqual(mat[5].modality, Modality.CONFIRMED_ABSENT)  # type: ignore[union-attr]
        self.assertEqual(mat[6].modality, Modality.UNOBSERVED)  # type: ignore[union-attr]

    def test_heartbeat_collector_blind_spot_vs_confirmed_absent(self) -> None:
        # Collector healthy in [0, 25] and [45, 60]; blind spot around 30..40; horizon=55
        exp = HeartbeatExpectation(
            start=0,
            end=60,
            interval=10,
            tolerance=2,
            active_windows=((0.0, 25.0), (45.0, 60.0)),
            horizon=55.0,
            source="node_a",
        )
        observed = [0.5, 10.1, 50.0]  # 20 missed in active window, 30 & 40 in blind spot, 60 beyond horizon
        ticks = dict(exp.materialize(observed))
        self.assertEqual(ticks[0], Known(0.5))
        self.assertEqual(ticks[10], Known(10.1))
        self.assertEqual(ticks[20].modality, Modality.CONFIRMED_ABSENT)  # type: ignore[union-attr]
        self.assertEqual(ticks[30].modality, Modality.UNOBSERVED)  # type: ignore[union-attr]
        self.assertEqual(ticks[40].modality, Modality.UNOBSERVED)  # type: ignore[union-attr]
        self.assertEqual(ticks[50], Known(50.0))
        self.assertEqual(ticks[60].modality, Modality.UNOBSERVED)  # type: ignore[union-attr]

    def test_causal_pair_sla_survivorship_bias(self) -> None:
        events = [
            {"id": "req1", "type": "start", "ts": 10.0},
            {"id": "req1", "type": "end", "ts": 12.0},
            {"id": "req2", "type": "start", "ts": 20.0},  # missed deadline=10 within horizon=100 -> LOST >= 10
            {"id": "req3", "type": "start", "ts": 95.0},  # still in-flight at horizon=100 -> UNOBSERVED >= 5
        ]
        exp = CausalPairExpectation(
            trigger_pred=lambda e: e["type"] == "start",
            follow_up_pred=lambda e: e["type"] == "end",
            key_fn=lambda e: e["id"],
            ts_fn=lambda e: e["ts"],
            deadline=10.0,
            horizon=100.0,
            active_windows=((0.0, 100.0),),
        )
        lats = dict(exp.materialize_latencies(events))
        self.assertEqual(lats["req1"], Known(2.0))
        self.assertEqual(lats["req2"].modality, Modality.LOST)  # type: ignore[union-attr]
        self.assertEqual(lats["req2"].domain, Interval(10.0, math.inf))  # type: ignore[union-attr]
        self.assertEqual(lats["req3"].modality, Modality.UNOBSERVED)  # type: ignore[union-attr]
        self.assertEqual(lats["req3"].domain, Interval(5.0, math.inf))  # type: ignore[union-attr]

        rep = n_mean(lats.values())
        self.assertAlmostEqual(rep.observed_value, 2.0)
        assert rep.bounds is not None
        # True mean latency is at least (2 + 10 + 5) / 3 = 5.667, proving survivorship bias!
        self.assertAlmostEqual(rep.bounds[0], 17.0 / 3.0, places=6)
        self.assertTrue(rep.bias_detected)
