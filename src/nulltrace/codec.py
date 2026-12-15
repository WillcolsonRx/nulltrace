"""Serialization codecs, HL7 FHIR adapter, and IEEE-754 quiet NaN payload codec."""

from __future__ import annotations

import json
import math
import struct
from typing import Any, Mapping

from .domain import UNCONSTRAINED, Domain, Interval
from .modality import Modality
from .provenance import Origin, TraceNode
from .record import EpistemicRecord
from .value import EpistemicValue, Known, Neg, neg

_TAG_NEG = "$neg"
_TAG_KNOWN = "$known"
_TAG_RECORD = "$record"


def to_dict(obj: Any) -> Any:
    """Convert EpistemicValue / EpistemicRecord to canonical JSON-safe structure."""
    if isinstance(obj, Known):
        v = obj.value
        if isinstance(v, dict) and (_TAG_NEG in v or _TAG_KNOWN in v or _TAG_RECORD in v):
            return {_TAG_KNOWN: v}
        return v
    if isinstance(obj, Neg):
        return {
            _TAG_NEG: {
                "modality": list(obj.modality.to_names()),
                "domain": obj.domain.to_dict(),
                "trace": obj.trace.to_dict(),
            }
        }
    if isinstance(obj, EpistemicRecord):
        return {_TAG_RECORD: {k: to_dict(v) for k, v in obj.items()}}
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_dict(v) for v in obj]
    return obj


def from_dict(data: Any, *, source: str = "json") -> Any:
    """Restore EpistemicValue / EpistemicRecord from canonical JSON representation."""
    if isinstance(data, dict):
        if _TAG_KNOWN in data and len(data) == 1:
            return Known(data[_TAG_KNOWN])
        if _TAG_NEG in data and len(data) == 1:
            payload = data[_TAG_NEG]
            modality = Modality.from_names(payload["modality"])
            domain = Domain.from_dict(payload.get("domain", {"type": "unconstrained"}))
            trace = TraceNode.from_dict(payload["trace"]) if "trace" in payload else TraceNode.leaf(modality)
            return Neg(modality, domain=domain, trace=trace)
        if _TAG_RECORD in data and len(data) == 1:
            rec_map = {k: from_dict(v, source=source) for k, v in data[_TAG_RECORD].items()}
            return EpistemicRecord(rec_map, source=source)
        return {k: from_dict(v, source=source) for k, v in data.items()}
    if isinstance(data, list):
        return [from_dict(v, source=source) for v in data]
    return data


def to_json(obj: Any, *, indent: int | None = None) -> str:
    return json.dumps(to_dict(obj), indent=indent)


def from_json(text: str, *, source: str = "json") -> Any:
    return from_dict(json.loads(text), source=source)


# --- HL7 FHIR data-absent-reason bidirectional adapter ---

_FHIR_TO_NULLTRACE: dict[str, tuple[Modality, str]] = {
    "unknown": (Modality.UNOBSERVED, "fhir:unknown"),
    "asked-unknown": (Modality.UNOBSERVED, "fhir:asked-unknown"),
    "temp-unknown": (Modality.UNOBSERVED, "fhir:temp-unknown"),
    "not-asked": (Modality.UNOBSERVED, "fhir:not-asked"),
    "asked-declined": (Modality.WITHHELD, "fhir:asked-declined"),
    "masked": (Modality.WITHHELD, "fhir:masked"),
    "not-permitted": (Modality.WITHHELD, "fhir:not-permitted"),
    "not-applicable": (Modality.INAPPLICABLE, "fhir:not-applicable"),
    "unsupported": (Modality.INAPPLICABLE, "fhir:unsupported"),
    "as-text": (Modality.LOST, "fhir:as-text"),
    "error": (Modality.LOST, "fhir:error"),
    "not-a-number": (Modality.LOST, "fhir:not-a-number"),
    "negative-infinity": (Modality.UNOBSERVED, "fhir:negative-infinity"),
    "positive-infinity": (Modality.UNOBSERVED, "fhir:positive-infinity"),
}


def from_fhir_absent_reason(
    code: str,
    *,
    source: str = "fhir",
    field: str | None = None,
    domain: Domain = UNCONSTRAINED,
) -> EpistemicValue:
    """Convert an HL7 FHIR data-absent-reason code into a typed Neg value."""
    key = code.strip().lower()
    if key not in _FHIR_TO_NULLTRACE:
        raise ValueError(f"Unknown FHIR data-absent-reason code: {code!r}")
    modality, reason = _FHIR_TO_NULLTRACE[key]
    if domain is UNCONSTRAINED:
        if key == "negative-infinity":
            domain = Interval(-math.inf, 0.0)
        elif key == "positive-infinity":
            domain = Interval(0.0, math.inf)
    return neg(modality, source=source, field=field, reason_code=reason, stage="fhir_ingest", domain=domain, auto_resolve=False)


def to_fhir_absent_reason(val: Neg) -> str:
    """Map a NullTrace Neg back to the closest HL7 FHIR data-absent-reason code."""
    if val.trace.origin and val.trace.origin.reason_code.startswith("fhir:"):
        candidate = val.trace.origin.reason_code[len("fhir:") :]
        if candidate in _FHIR_TO_NULLTRACE:
            return candidate
    if val.modality.is_inapplicable:
        return "not-applicable"
    if val.modality & Modality.WITHHELD:
        return "masked"
    if val.modality & Modality.LOST:
        return "error"
    if val.modality & Modality.CONFIRMED_ABSENT:
        return "not-applicable"
    return "unknown"


# --- IEEE-754 Quiet NaN 51-bit Payload Storage Codec ---
# Layout (64-bit IEEE-754 double, big-endian conceptual bits):
#   bit 63      : 0 (sign)
#   bits 62..52 : 0x7FF (NaN exponent)
#   bit 51      : 1 (quiet NaN bit)
#   bits 50..43 : 0x4E (8-bit 'N' NullTrace magic signature)
#   bits 42..37 : 6-bit Modality mask (1..63)
#   bits 36..0  : 37-bit unsigned payload tag (0 .. 137,438,953,471)

_QNAN_PREFIX = 0x7FF8_0000_0000_0000
_NAN_MAGIC = 0x4E
_MAGIC_SHIFT = 43
_MOD_SHIFT = 37
_TAG_MASK = (1 << 37) - 1
_MOD_MASK = 0x3F
_MAGIC_MASK = 0xFF


def pack_nan(modality: Modality, tag: int = 0) -> float:
    """Encode a Modality + 37-bit tag inside an 8-byte IEEE-754 quiet NaN."""
    mod_bits = int(modality)
    if mod_bits <= 0 or mod_bits > _MOD_MASK:
        raise ValueError(f"Modality out of 6-bit range: {modality!r}")
    if tag < 0 or tag > _TAG_MASK:
        raise ValueError(f"Tag must fit in 37 bits (0..{_TAG_MASK}), got {tag}")
    bits = _QNAN_PREFIX | (_NAN_MAGIC << _MAGIC_SHIFT) | (mod_bits << _MOD_SHIFT) | tag
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def unpack_nan(value: float) -> tuple[Modality, int] | None:
    """Decode (Modality, tag) from a tagged quiet NaN, or None if ordinary float/NaN."""
    if not isinstance(value, float) or not math.isnan(value):
        return None
    bits = struct.unpack("<Q", struct.pack("<d", value))[0]
    if (bits & _QNAN_PREFIX) != _QNAN_PREFIX:
        return None
    if ((bits >> _MAGIC_SHIFT) & _MAGIC_MASK) != _NAN_MAGIC:
        return None
    mod_bits = (bits >> _MOD_SHIFT) & _MOD_MASK
    if mod_bits == 0:
        return None
    tag = bits & _TAG_MASK
    return Modality(mod_bits), tag


def is_tagged_nan(value: float) -> bool:
    return unpack_nan(value) is not None
