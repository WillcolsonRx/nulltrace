"""Epistemic modalities for Negative Information Engineering."""

from __future__ import annotations

from enum import IntFlag
from typing import Iterable


class Modality(IntFlag):
    """Bitmask join-semilattice of epistemic absence modalities."""

    INAPPLICABLE = 1 << 0
    CONFIRMED_ABSENT = 1 << 1
    UNOBSERVED = 1 << 2
    WITHHELD = 1 << 3
    LOST = 1 << 4
    CONFLICTED = 1 << 5

    @property
    def is_atomic(self) -> bool:
        return self.bit_count() == 1

    @property
    def is_existent_opaque(self) -> bool:
        return bool(self) and (self & ~EXISTENT_OPAQUE) == 0

    @property
    def is_non_existent(self) -> bool:
        return bool(self & NON_EXISTENT)

    @property
    def is_inapplicable(self) -> bool:
        return bool(self & Modality.INAPPLICABLE)

    @property
    def is_confirmed_absent(self) -> bool:
        return bool(self & Modality.CONFIRMED_ABSENT)

    def combine(self, other: Modality) -> Modality:
        return self | other

    def atoms(self) -> tuple[Modality, ...]:
        return tuple(m for m in ATOMIC_MODALITIES if self & m)

    def to_names(self) -> tuple[str, ...]:
        return tuple(_MODALITY_NAMES[m] for m in ATOMIC_MODALITIES if self & m)

    @classmethod
    def from_names(cls, names: Iterable[str]) -> Modality:
        mask = cls(0)
        for raw in names:
            key = raw.strip().lower()
            if key not in _NAME_TO_MODALITY:
                raise ValueError(f"Unknown modality name: {raw!r}")
            mask |= _NAME_TO_MODALITY[key]
        if not mask:
            raise ValueError("Modality cannot be empty")
        return mask

    def short_label(self) -> str:
        return "|".join(self.to_names())


ATOMIC_MODALITIES: tuple[Modality, ...] = (
    Modality.INAPPLICABLE,
    Modality.CONFIRMED_ABSENT,
    Modality.UNOBSERVED,
    Modality.WITHHELD,
    Modality.LOST,
    Modality.CONFLICTED,
)

EXISTENT_OPAQUE: Modality = (
    Modality.UNOBSERVED | Modality.WITHHELD | Modality.LOST | Modality.CONFLICTED
)
NON_EXISTENT: Modality = Modality.INAPPLICABLE | Modality.CONFIRMED_ABSENT

_MODALITY_NAMES: dict[Modality, str] = {
    Modality.INAPPLICABLE: "inapplicable",
    Modality.CONFIRMED_ABSENT: "confirmed_absent",
    Modality.UNOBSERVED: "unobserved",
    Modality.WITHHELD: "withheld",
    Modality.LOST: "lost",
    Modality.CONFLICTED: "conflicted",
}

_NAME_TO_MODALITY: dict[str, Modality] = {v: k for k, v in _MODALITY_NAMES.items()}
