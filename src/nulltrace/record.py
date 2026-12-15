"""EpistemicRecord: schema-aware record wrapper with negative-space lifting."""

from __future__ import annotations

from typing import Any, Iterator, Mapping, Sequence

from .expect import FieldExpectation
from .modality import Modality
from .value import EpistemicValue, Known, Neg, lift


class EpistemicRecord(Mapping[str, EpistemicValue]):
    """Immutable mapping from field names to EpistemicValue."""

    __slots__ = ("_fields",)

    def __init__(self, fields: Mapping[str, Any], *, source: str = "record") -> None:
        self._fields: dict[str, EpistemicValue] = {
            k: (v if isinstance(v, EpistemicValue) else lift(v, source=source, field=k))
            for k, v in fields.items()
        }

    @classmethod
    def from_expectations(
        cls,
        raw: Mapping[str, Any],
        expectations: Sequence[FieldExpectation],
        *,
        source: str = "record",
        include_extra: bool = True,
    ) -> EpistemicRecord:
        fields: dict[str, EpistemicValue] = {}
        handled: set[str] = set()
        for exp in expectations:
            fields[exp.field] = exp.evaluate(raw, source=source)
            handled.add(exp.field)
        if include_extra:
            for k, v in raw.items():
                if k not in handled:
                    fields[k] = v if isinstance(v, EpistemicValue) else lift(v, source=source, field=k)
        instance = cls.__new__(cls)
        instance._fields = fields
        return instance

    def __getitem__(self, key: str) -> EpistemicValue:
        return self._fields[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._fields)

    def __len__(self) -> int:
        return len(self._fields)

    def present_fields(self) -> dict[str, Any]:
        return {k: v.value for k, v in self._fields.items() if isinstance(v, Known)}

    def absent_fields(self) -> dict[str, Neg]:
        return {k: v for k, v in self._fields.items() if isinstance(v, Neg)}

    def by_modality(self, modality: Modality) -> dict[str, Neg]:
        return {k: v for k, v in self._fields.items() if isinstance(v, Neg) and bool(v.modality & modality)}

    def completeness(self, *, exclude_inapplicable: bool = True) -> float:
        applicable = [
            v
            for v in self._fields.values()
            if not (exclude_inapplicable and isinstance(v, Neg) and v.modality.is_inapplicable)
        ]
        if not applicable:
            return 1.0
        present = sum(1 for v in applicable if isinstance(v, Known))
        return present / len(applicable)

    def __repr__(self) -> str:
        return f"EpistemicRecord({self._fields!r})"
