"""Partial-knowledge constraint domains for absent values."""

from __future__ import annotations

import math
from typing import Any, Iterable

Number = int | float


def _mul_finite_real(a: float, b: float) -> float:
    """Multiply interval endpoints where ±inf bounds finite real realizations."""
    if a == 0.0 or b == 0.0:
        return 0.0
    return a * b


def _safe_num(val: Number) -> float:
    if isinstance(val, bool):
        raise TypeError("Booleans are not numeric interval bounds")
    f = float(val)
    if math.isnan(f):
        raise ValueError("NaN is not a valid domain bound")
    return f


class Domain:
    """Base class for partial knowledge constraints on an absent value."""

    __slots__ = ()

    @property
    def is_singleton(self) -> bool:
        return False

    def singleton_value(self) -> Any:
        raise ValueError("Domain is not a singleton")

    def contains(self, value: Any) -> bool:
        return True

    def to_dict(self) -> dict[str, Any]:
        return {"type": "unconstrained"}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> Domain:
        kind = data.get("type", "unconstrained")
        if kind == "unconstrained":
            return UNCONSTRAINED
        if kind == "interval":
            lo = data["lo"]
            hi = data["hi"]
            lo_f = -math.inf if lo == "-inf" else (math.inf if lo == "inf" else float(lo))
            hi_f = -math.inf if hi == "-inf" else (math.inf if hi == "inf" else float(hi))
            return Interval(lo_f, hi_f, integer_only=bool(data.get("integer_only", False)))
        if kind == "bool":
            return BoolDomain(
                can_be_true=bool(data.get("can_be_true", True)),
                can_be_false=bool(data.get("can_be_false", True)),
            )
        if kind == "choice_set":
            raw_one_of = data.get("one_of")
            one_of = frozenset(raw_one_of) if raw_one_of is not None else None
            excluded = frozenset(data.get("excluded", ()))
            return ChoiceSet(one_of=one_of, excluded=excluded)
        raise ValueError(f"Unknown domain type: {kind!r}")


class Unconstrained(Domain):
    """Total ignorance about the underlying value's domain."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "Unconstrained()"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Unconstrained)

    def __hash__(self) -> int:
        return hash("Unconstrained")


UNCONSTRAINED = Unconstrained()


class Interval(Domain):
    """Closed real (or integer) interval ``[lo, hi]`` over finite numbers."""

    __slots__ = ("lo", "hi", "integer_only")

    def __init__(
        self,
        lo: Number = -math.inf,
        hi: Number = math.inf,
        *,
        integer_only: bool = False,
    ) -> None:
        lo_f = _safe_num(lo)
        hi_f = _safe_num(hi)
        if integer_only:
            if math.isfinite(lo_f):
                lo_f = float(math.ceil(lo_f))
            if math.isfinite(hi_f):
                hi_f = float(math.floor(hi_f))
        if lo_f > hi_f:
            raise ValueError(f"Empty interval: [{lo_f}, {hi_f}]")
        if lo_f == math.inf or hi_f == -math.inf:
            raise ValueError(f"Degenerate infinite singleton interval: [{lo_f}, {hi_f}]")
        self.lo: float = lo_f
        self.hi: float = hi_f
        self.integer_only: bool = bool(integer_only)

    @classmethod
    def point(cls, val: Number) -> Interval:
        return cls(val, val, integer_only=isinstance(val, int) and not isinstance(val, bool))

    @classmethod
    def unbounded(cls, *, integer_only: bool = False) -> Interval:
        return cls(-math.inf, math.inf, integer_only=integer_only)

    @property
    def is_bounded(self) -> bool:
        return math.isfinite(self.lo) and math.isfinite(self.hi)

    @property
    def is_singleton(self) -> bool:
        return self.lo == self.hi and math.isfinite(self.lo)

    def singleton_value(self) -> Number:
        if not self.is_singleton:
            raise ValueError("Interval is not a singleton")
        if self.integer_only:
            return int(self.lo)
        return self.lo

    @property
    def width(self) -> float:
        return self.hi - self.lo

    def contains(self, value: Any) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if math.isnan(value):
            return False
        if self.integer_only and isinstance(value, float) and not value.is_integer():
            return False
        return self.lo <= value <= self.hi

    def contains_zero(self) -> bool:
        return self.lo <= 0.0 <= self.hi

    def add(self, other: Interval) -> Interval:
        return Interval(
            self.lo + other.lo,
            self.hi + other.hi,
            integer_only=self.integer_only and other.integer_only,
        )

    def sub(self, other: Interval) -> Interval:
        return Interval(
            self.lo - other.hi,
            self.hi - other.lo,
            integer_only=self.integer_only and other.integer_only,
        )

    def neg(self) -> Interval:
        return Interval(-self.hi, -self.lo, integer_only=self.integer_only)

    def abs(self) -> Interval:
        if self.lo >= 0.0:
            return self
        if self.hi <= 0.0:
            return self.neg()
        return Interval(0.0, max(-self.lo, self.hi), integer_only=self.integer_only)

    def mul(self, other: Interval) -> Interval:
        if self.is_singleton and self.lo == 0.0:
            return Interval(0.0, 0.0, integer_only=self.integer_only and other.integer_only)
        if other.is_singleton and other.lo == 0.0:
            return Interval(0.0, 0.0, integer_only=self.integer_only and other.integer_only)
        products = (
            _mul_finite_real(self.lo, other.lo),
            _mul_finite_real(self.lo, other.hi),
            _mul_finite_real(self.hi, other.lo),
            _mul_finite_real(self.hi, other.hi),
        )
        return Interval(
            min(products),
            max(products),
            integer_only=self.integer_only and other.integer_only,
        )

    def div(self, other: Interval) -> tuple[Interval, bool]:
        """Divide by ``other``, returning ``(result_interval, may_divide_by_zero)``."""
        if other.lo > 0.0 or other.hi < 0.0:
            if other.hi < 0.0:
                inv_lo = 1.0 / other.hi if math.isfinite(other.hi) else 0.0
                inv_hi = 1.0 / other.lo if math.isfinite(other.lo) else 0.0
                if inv_lo > inv_hi:
                    inv_lo, inv_hi = inv_hi, inv_lo
            else:
                inv_lo = 0.0 if not math.isfinite(other.hi) else 1.0 / other.hi
                inv_hi = 1.0 / other.lo
            inv = Interval(inv_lo, inv_hi, integer_only=False)
            return self.mul(inv), False

        if other.lo == 0.0 and other.hi == 0.0:
            return Interval.unbounded(), True
        if other.lo == 0.0 and self.lo >= 0.0:
            lo_res = 0.0 if not math.isfinite(other.hi) else self.lo / other.hi
            return Interval(lo_res, math.inf), True
        if other.hi == 0.0 and self.hi <= 0.0:
            lo_res = 0.0 if not math.isfinite(other.lo) else self.hi / other.lo
            return Interval(lo_res, math.inf), True
        return Interval.unbounded(), True

    def min_with(self, other: Interval) -> Interval:
        return Interval(
            min(self.lo, other.lo),
            min(self.hi, other.hi),
            integer_only=self.integer_only and other.integer_only,
        )

    def max_with(self, other: Interval) -> Interval:
        return Interval(
            max(self.lo, other.lo),
            max(self.hi, other.hi),
            integer_only=self.integer_only and other.integer_only,
        )

    def hull(self, other: Interval) -> Interval:
        return Interval(
            min(self.lo, other.lo),
            max(self.hi, other.hi),
            integer_only=self.integer_only and other.integer_only,
        )

    def intersect(self, other: Interval) -> Interval | None:
        lo = max(self.lo, other.lo)
        hi = min(self.hi, other.hi)
        int_only = self.integer_only or other.integer_only
        if int_only:
            if math.isfinite(lo):
                lo = float(math.ceil(lo))
            if math.isfinite(hi):
                hi = float(math.floor(hi))
        if lo > hi:
            return None
        return Interval(lo, hi, integer_only=int_only)

    def cmp_lt(self, other: Interval) -> bool | None:
        if self.hi < other.lo:
            return True
        if self.lo >= other.hi:
            return False
        return None

    def cmp_le(self, other: Interval) -> bool | None:
        if self.hi <= other.lo:
            return True
        if self.lo > other.hi:
            return False
        return None

    def cmp_eq(self, other: Interval) -> bool | None:
        if self.is_singleton and other.is_singleton and self.lo == other.lo:
            return True
        if self.hi < other.lo or other.hi < self.lo:
            return False
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "interval",
            "lo": "-inf" if self.lo == -math.inf else ("inf" if self.lo == math.inf else self.lo),
            "hi": "-inf" if self.hi == -math.inf else ("inf" if self.hi == math.inf else self.hi),
            "integer_only": self.integer_only,
        }

    def __repr__(self) -> str:
        suffix = ", int" if self.integer_only else ""
        return f"Interval([{self.lo}, {self.hi}]{suffix})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, Interval)
            and self.lo == other.lo
            and self.hi == other.hi
            and self.integer_only == other.integer_only
        )

    def __hash__(self) -> int:
        return hash((self.lo, self.hi, self.integer_only))


class BoolDomain(Domain):
    """Possible-worlds boolean domain."""

    __slots__ = ("can_be_true", "can_be_false")

    def __init__(self, can_be_true: bool = True, can_be_false: bool = True) -> None:
        if not can_be_true and not can_be_false:
            raise ValueError("BoolDomain cannot be empty")
        self.can_be_true = bool(can_be_true)
        self.can_be_false = bool(can_be_false)

    @property
    def is_singleton(self) -> bool:
        return self.can_be_true != self.can_be_false

    def singleton_value(self) -> bool:
        if not self.is_singleton:
            raise ValueError("BoolDomain is not a singleton")
        return self.can_be_true

    def contains(self, value: Any) -> bool:
        if not isinstance(value, bool):
            return False
        return self.can_be_true if value else self.can_be_false

    def invert(self) -> BoolDomain:
        return BoolDomain(can_be_true=self.can_be_false, can_be_false=self.can_be_true)

    def and_with(self, other: BoolDomain) -> BoolDomain:
        return BoolDomain(
            can_be_true=self.can_be_true and other.can_be_true,
            can_be_false=self.can_be_false or other.can_be_false,
        )

    def or_with(self, other: BoolDomain) -> BoolDomain:
        return BoolDomain(
            can_be_true=self.can_be_true or other.can_be_true,
            can_be_false=self.can_be_false and other.can_be_false,
        )

    def hull(self, other: BoolDomain) -> BoolDomain:
        return BoolDomain(
            can_be_true=self.can_be_true or other.can_be_true,
            can_be_false=self.can_be_false or other.can_be_false,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "bool",
            "can_be_true": self.can_be_true,
            "can_be_false": self.can_be_false,
        }

    def __repr__(self) -> str:
        return f"BoolDomain(T={self.can_be_true}, F={self.can_be_false})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, BoolDomain)
            and self.can_be_true == other.can_be_true
            and self.can_be_false == other.can_be_false
        )

    def __hash__(self) -> int:
        return hash((self.can_be_true, self.can_be_false))


BOOL_ANY = BoolDomain(True, True)


class ChoiceSet(Domain):
    """Finite candidate set and/or explicit exclusions for categorical values."""

    __slots__ = ("one_of", "excluded")

    def __init__(
        self,
        one_of: Iterable[Any] | None = None,
        excluded: Iterable[Any] = (),
    ) -> None:
        excl = frozenset(excluded)
        if one_of is not None:
            cand = frozenset(one_of) - excl
            if not cand:
                raise ValueError("ChoiceSet candidate domain cannot be empty")
            self.one_of: frozenset[Any] | None = cand
            self.excluded: frozenset[Any] = frozenset()
        else:
            self.one_of = None
            self.excluded = excl

    @property
    def is_singleton(self) -> bool:
        return self.one_of is not None and len(self.one_of) == 1

    def singleton_value(self) -> Any:
        if not self.is_singleton or self.one_of is None:
            raise ValueError("ChoiceSet is not a singleton")
        return next(iter(self.one_of))

    def contains(self, value: Any) -> bool:
        if self.one_of is not None:
            return value in self.one_of
        return value not in self.excluded

    def cmp_eq(self, other_val: Any) -> bool | None:
        if self.one_of is not None:
            if other_val not in self.one_of:
                return False
            if len(self.one_of) == 1:
                return True
            return None
        if other_val in self.excluded:
            return False
        return None

    def hull(self, other: ChoiceSet) -> ChoiceSet:
        if self.one_of is not None and other.one_of is not None:
            return ChoiceSet(one_of=self.one_of | other.one_of)
        if self.one_of is None and other.one_of is None:
            return ChoiceSet(one_of=None, excluded=self.excluded & other.excluded)
        if self.one_of is None:
            return ChoiceSet(one_of=None, excluded=self.excluded - other.one_of)  # type: ignore[arg-type]
        return ChoiceSet(one_of=None, excluded=other.excluded - self.one_of)

    def intersect(self, other: ChoiceSet) -> ChoiceSet | None:
        if self.one_of is not None and other.one_of is not None:
            inter = self.one_of & other.one_of
            return ChoiceSet(one_of=inter) if inter else None
        if self.one_of is not None:
            inter = self.one_of - other.excluded
            return ChoiceSet(one_of=inter) if inter else None
        if other.one_of is not None:
            inter = other.one_of - self.excluded
            return ChoiceSet(one_of=inter) if inter else None
        return ChoiceSet(one_of=None, excluded=self.excluded | other.excluded)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "choice_set",
            "one_of": sorted(self.one_of, key=repr) if self.one_of is not None else None,
            "excluded": sorted(self.excluded, key=repr),
        }

    def __repr__(self) -> str:
        if self.one_of is not None:
            return f"ChoiceSet(one_of={set(self.one_of)!r})"
        return f"ChoiceSet(excluded={set(self.excluded)!r})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, ChoiceSet)
            and self.one_of == other.one_of
            and self.excluded == other.excluded
        )

    def __hash__(self) -> int:
        return hash((self.one_of, self.excluded))
