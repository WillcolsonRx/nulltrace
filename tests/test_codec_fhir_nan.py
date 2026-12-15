import array
import io
import json
import math
import unittest
from contextlib import redirect_stdout

from nulltrace import (
    EpistemicRecord,
    Interval,
    Known,
    Modality,
    Neg,
    from_fhir_absent_reason,
    from_json,
    is_tagged_nan,
    n_mean,
    pack_nan,
    to_fhir_absent_reason,
    to_json,
    unpack_nan,
    withheld,
)
from nulltrace.cli import main as cli_main


class TestCodecFhirNanCli(unittest.TestCase):
    def test_json_roundtrip_and_escaping(self) -> None:
        a = withheld(source="vault", field="x", reason_code="pii", domain=Interval(10, 20))
        expr = a + a
        rec = EpistemicRecord({"metric": expr, "literal_like": Known({"$neg": "raw_user_key"})})
        encoded = to_json(rec)
        decoded = from_json(encoded)
        self.assertIsInstance(decoded, EpistemicRecord)
        self.assertEqual(decoded["metric"], expr)
        self.assertEqual(decoded["literal_like"], Known({"$neg": "raw_user_key"}))

        rep = n_mean([Known(10), a])
        rep_json = json.dumps(rep.to_dict())
        self.assertIn("bounds", rep_json)

    def test_fhir_bidirectional_mapping(self) -> None:
        codes = [
            "unknown",
            "asked-unknown",
            "temp-unknown",
            "not-asked",
            "asked-declined",
            "masked",
            "not-permitted",
            "not-applicable",
            "unsupported",
            "as-text",
            "error",
            "not-a-number",
            "negative-infinity",
            "positive-infinity",
        ]
        for code in codes:
            ev = from_fhir_absent_reason(code, field="obs")
            assert isinstance(ev, Neg)
            self.assertEqual(to_fhir_absent_reason(ev), code)

        self.assertEqual(from_fhir_absent_reason("masked").modality, Modality.WITHHELD)
        self.assertEqual(from_fhir_absent_reason("not-applicable").modality, Modality.INAPPLICABLE)
        self.assertEqual(from_fhir_absent_reason("error").modality, Modality.LOST)

    def test_ieee754_nan_payload_codec_array_d(self) -> None:
        # Verify ordinary float and untagged NaN are not misidentified
        self.assertIsNone(unpack_nan(0.0))
        self.assertIsNone(unpack_nan(3.14))
        self.assertIsNone(unpack_nan(float("nan")))
        self.assertFalse(is_tagged_nan(float("nan")))

        # Test all 63 non-zero modality masks and boundary 37-bit tags inside compact array('d')
        buf = array.array("d")
        expected: list[tuple[Modality, int]] = []
        max_tag = (1 << 37) - 1
        for m_bits in range(1, 64):
            mod = Modality(m_bits)
            tag = max_tag if m_bits == 63 else (m_bits * 1234567)
            expected.append((mod, tag))
            buf.append(pack_nan(mod, tag))

        self.assertEqual(buf.itemsize, 8)
        for idx, val in enumerate(buf):
            self.assertTrue(math.isnan(val))
            self.assertEqual(unpack_nan(val), expected[idx])

    def test_cli_summarize_and_diff_seq(self) -> None:
        import tempfile
        import os

        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "data.jsonl")
            with open(p1, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"age": 30}) + "\n")
                fh.write(json.dumps({"age": json.loads(to_json(withheld(source="ehr", domain=Interval(65, 90))))}) + "\n")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["summarize", p1, "--field", "age", "--op", "mean", "--json"])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["bias_detected"])
            self.assertEqual(out["bounds"], [47.5, 60.0])

            p2 = os.path.join(tmp, "seq.jsonl")
            with open(p2, "w", encoding="utf-8") as fh:
                for sid in (1, 3):
                    fh.write(json.dumps({"id": sid}) + "\n")

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli_main(["diff-seq", p2, "--start", "1", "--end", "4", "--horizon", "3", "--field", "id", "--json"])
            self.assertEqual(rc2, 0)
            seq_out = json.loads(buf2.getvalue())
            self.assertEqual(seq_out["2"]["$neg"]["modality"], ["lost"])
            self.assertEqual(seq_out["4"]["$neg"]["modality"], ["unobserved"])
