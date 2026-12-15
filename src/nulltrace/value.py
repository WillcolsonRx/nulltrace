"""Core EpistemicValue algebra: Known, Neg, supervaluation, and reconciliation."""

from __future__ import annotations

import math
from typing import Any, Iterable

from .domain import (
    BOOL_ANY,
    UNCONSTRAINED,
    BoolDomain,
    ChoiceSet,
    Domain,
    Interval,
    Number,
)
from .modality import Modality
from .provenance import Origin, TraceNode


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


class AbsentValueError(ValueError):
    """Raised when unwrapping a Neg value without providing a default/policy."""

    def __init__(self, neg_val: Neg) -> None:
        self.neg = neg_val
        super().__init__(f"Cannot unwrap absent value: {neg_val!r}")


class EpistemicValue:
    """Base type for values in E(D) = Known(D) U Neg(Modality, Domain, Trace)."""

    __slots__ = ()

    @property
    def is_present(self) -> bool:
        return False

    @property
    def is_absent(self) -> bool:
        return False

    def unwrap(self) -> Any:
        raise NotImplementedError

    def unwrap_or(self, default: Any) -> Any:
        raise NotImplementedError

    def coalesce(self, default: Any, *, on: Modality | None = None) -> EpistemicValue:
        raise NotImplementedError

    def __add__(self, other: Any) -> EpistemicValue:
        return _binary_arith("+", self, _coerce(other))

    def __radd__(self, other: Any) -> EpistemicValue:
        return _binary_arith("+", _coerce(other), self)

    def __sub__(self, other: Any) -> EpistemicValue:
        return _binary_arith("-", self, _coerce(other))

    def __rsub__(self, other: Any) -> EpistemicValue:
        return _binary_arith("-", _coerce(other), self)

    def __mul__(self, other: Any) -> EpistemicValue:
        return _binary_arith("*", self, _coerce(other))

    def __rmul__(self, other: Any) -> EpistemicValue:
        return _binary_arith("*", _coerce(other), self)

    def __truediv__(self, other: Any) -> EpistemicValue:
        return _binary_arith("/", self, _coerce(other))

    def __rtruediv__(self, other: Any) -> EpistemicValue:
        return _binary_arith("/", _coerce(other), self)

    def __neg__(self) -> EpistemicValue:
        return _unary_arith("neg", self)

    def __pos__(self) -> EpistemicValue:
        return self

    def __abs__(self) -> EpistemicValue:
        return _unary_arith("abs", self)

    def __and__(self, other: Any) -> EpistemicValue:
        return ep_and(self, _coerce(other))

    def __rand__(self, other: Any) -> EpistemicValue:
        return ep_and(_coerce(other), self)

    def __or__(self, other: Any) -> EpistemicValue:
        return ep_or(self, _coerce(other))

    def __ror__(self, other: Any) -> EpistemicValue:
        return ep_or(_coerce(other), self)

    def __invert__(self) -> EpistemicValue:
        return ep_not(self)

    def __lt__(self, other: Any) -> EpistemicValue:
        return _compare("<", self, _coerce(other))

    def __le__(self, other: Any) -> EpistemicValue:
        return _compare("<=", self, _coerce(other))

    def __gt__(self, other: Any) -> EpistemicValue:
        return _compare(">", self, _coerce(other))

    def __ge__(self, other: Any) -> EpistemicValue:
        return _compare(">=", self, _coerce(other))

    def eq(self, other: Any) -> EpistemicValue:
        return _compare("==", self, _coerce(other))

    def ne(self, other: Any) -> EpistemicValue:
        return _compare("!=", self, _coerce(other))


class Known(EpistemicValue):
    """A concrete, observed value."""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        if isinstance(value, EpistemicValue):
            raise TypeError("Cannot nest EpistemicValue inside Known")
        if value is None:
            raise TypeError("Known(None) is disallowed; use Neg or lift()")
        if isinstance(value, float) and math.isnan(value):
            raise ValueError("Known(NaN) is disallowed; use Neg or lift()")
        self.value = value

    @property
    def is_present(self) -> bool:
        return True

    def unwrap(self) -> Any:
        return self.value

    def unwrap_or(self, default: Any) -> Any:
        return self.value

    def coalesce(self, default: Any, *, on: Modality | None = None) -> EpistemicValue:
        return self

    def __bool__(self) -> bool:
        return bool(self.value)

    def __repr__(self) -> str:
        return f"Known({self.value!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Known):
            return False
        if isinstance(self.value, bool) != isinstance(other.value, bool):
            return False
        return bool(self.value == other.value)

    def __hash__(self) -> int:
        return hash((Known, isinstance(self.value, bool), self.value))


class Neg(EpistemicValue):
    """First-class Negative Trace preserving modality, bounds, and lineage."""

    __slots__ = ("modality", "domain", "trace")

    def __init__(
        self,
        modality: Modality,
        domain: Domain = UNCONSTRAINED,
        trace: TraceNode | None = None,
    ) -> None:
        if not isinstance(modality, Modality) or not modality:
            raise ValueError("Neg requires a non-empty Modality")
        self.modality: Modality = modality
        self.domain: Domain = domain
        self.trace: TraceNode = trace if trace is not None else TraceNode.leaf(modality)

    @property
    def is_absent(self) -> bool:
        return True

    def unwrap(self) -> Any:
        raise AbsentValueError(self)

    def unwrap_or(self, default: Any) -> Any:
        return default

    def coalesce(self, default: Any, *, on: Modality | None = None) -> EpistemicValue:
        if on is None or bool(self.modality & on):
            return Known(default)
        return self

    def resolve(self) -> EpistemicValue:
        """Collapse to Known if existent-opaque and constrained to a singleton."""
        if self.modality.is_existent_opaque and self.domain.is_singleton:
            return Known(self.domain.singleton_value())
        return self

    def explain(self) -> str:
        return self.trace.explain()

    def __bool__(self) -> bool:
        raise TypeError(
            "Truth value of Neg is ambiguous; use .is_present, .is_absent, or .coalesce()"
        )

    def __repr__(self) -> str:
        dom = "" if isinstance(self.domain, type(UNCONSTRAINED)) else f", domain={self.domain!r}"
        return f"Neg({self.modality.short_label()}{dom}, trace={self.trace.explain()!r})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, Neg)
            and self.modality == other.modality
            and self.domain == other.domain
            and self.trace.explain() == other.trace.explain()
        )

    def __hash__(self) -> int:
        return hash((Neg, self.modality, self.domain, self.trace.explain()))


def known(value: Any) -> Known:
    return Known(value)


def neg(
    modality: Modality,
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "unspecified",
    stage: str | None = None,
    detail: str | None = None,
    domain: Domain = UNCONSTRAINED,
    note: str | None = None,
    auto_resolve: bool = True,
) -> EpistemicValue:
    origin = Origin(source, field=field, reason_code=reason_code, stage=stage, detail=detail)
    node = TraceNode.leaf(modality, origin=origin, note=note)
    val = Neg(modality, domain=domain, trace=node)
    return val.resolve() if auto_resolve else val


def unobserved(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "unobserved",
    domain: Domain = UNCONSTRAINED,
    stage: str | None = None,
    detail: str | None = None,
) -> EpistemicValue:
    return neg(
        Modality.UNOBSERVED,
        source=source,
        field=field,
        reason_code=reason_code,
        stage=stage,
        detail=detail,
        domain=domain,
    )


def withheld(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "redacted",
    domain: Domain = UNCONSTRAINED,
    stage: str | None = None,
    detail: str | None = None,
) -> EpistemicValue:
    return neg(
        Modality.WITHHELD,
        source=source,
        field=field,
        reason_code=reason_code,
        stage=stage,
        detail=detail,
        domain=domain,
    )


def lost(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "dropped",
    domain: Domain = UNCONSTRAINED,
    stage: str | None = None,
    detail: str | None = None,
) -> EpistemicValue:
    return neg(
        Modality.LOST,
        source=source,
        field=field,
        reason_code=reason_code,
        stage=stage,
        detail=detail,
        domain=domain,
    )


def inapplicable(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "not_applicable",
    stage: str | None = None,
    detail: str | None = None,
) -> Neg:
    origin = Origin(source, field=field, reason_code=reason_code, stage=stage, detail=detail)
    return Neg(Modality.INAPPLICABLE, domain=UNCONSTRAINED, trace=TraceNode.leaf(Modality.INAPPLICABLE, origin=origin))


def confirmed_absent(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "confirmed_absent",
    stage: str | None = None,
    detail: str | None = None,
) -> Neg:
    origin = Origin(source, field=field, reason_code=reason_code, stage=stage, detail=detail)
    return Neg(
        Modality.CONFIRMED_ABSENT,
        domain=UNCONSTRAINED,
        trace=TraceNode.leaf(Modality.CONFIRMED_ABSENT, origin=origin),
    )


def conflicted(
    *,
    source: str = "unspecified",
    field: str | None = None,
    reason_code: str = "conflicted",
    domain: Domain = UNCONSTRAINED,
    stage: str | None = None,
    detail: str | None = None,
) -> EpistemicValue:
    return neg(
        Modality.CONFLICTED,
        source=source,
        field=field,
        reason_code=reason_code,
        stage=stage,
        detail=detail,
        domain=domain,
    )


def lift(
    val: Any,
    *,
    source: str = "ingest",
    field: str | None = None,
    null_modality: Modality = Modality.UNOBSERVED,
    null_reason: str = "null_value",
    nan_modality: Modality = Modality.LOST,
    nan_reason: str = "ieee_nan",
    sentinels: dict[Any, tuple[Modality, str]] | None = None,
) -> EpistemicValue:
    """Lift raw Python/JSON/CSV values into EpistemicValue without losing missingness."""
    if isinstance(val, EpistemicValue):
        return val
    if val is None:
        return neg(null_modality, source=source, field=field, reason_code=null_reason)
    if isinstance(val, float) and math.isnan(val):
        return neg(nan_modality, source=source, field=field, reason_code=nan_reason)
    if sentinels and val in sentinels:
        mod, reason = sentinels[val]
        return neg(mod, source=source, field=field, reason_code=reason)
    return Known(val)


def _coerce(val: Any) -> EpistemicValue:
    if isinstance(val, EpistemicValue):
        return val
    return lift(val, source="literal")


def _resolve_neg(modality: Modality, domain: Domain, trace: TraceNode) -> EpistemicValue:
    if modality.is_existent_opaque and domain.is_singleton:
        return Known(domain.singleton_value())
    return Neg(modality, domain=domain, trace=trace)


def _as_numeric_interval(ev: EpistemicValue) -> tuple[Interval | None, bool]:
    """Return (interval, is_existent_concrete_or_opaque)."""
    if isinstance(ev, Known):
        if not _is_number(ev.value):
            raise TypeError(f"Expected numeric value, got {type(ev.value).__name__}")
        return Interval.point(ev.value), True
    assert isinstance(ev, Neg)
    if not ev.modality.is_existent_opaque:
        return None, False
    if isinstance(ev.domain, Interval):
        return ev.domain, True
    if ev.domain is UNCONSTRAINED or isinstance(ev.domain, type(UNCONSTRAINED)):
        return Interval.unbounded(), True
    raise TypeError(f"Non-numeric domain {ev.domain!r} cannot participate in arithmetic")


def _unary_arith(op: str, a: EpistemicValue) -> EpistemicValue:
    if isinstance(a, Known):
        if not _is_number(a.value):
            raise TypeError(f"Expected numeric value for {op}, got {type(a.value).__name__}")
        return Known(-a.value if op == "neg" else abs(a.value))
    assert isinstance(a, Neg)
    trace = TraceNode.derive(op, a.modality, (a.trace,))
    if not a.modality.is_existent_opaque:
        return Neg(a.modality, UNCONSTRAINED, trace)
    iv, _ = _as_numeric_interval(a)
    assert iv is not None
    res_iv = iv.neg() if op == "neg" else iv.abs()
    return _resolve_neg(a.modality, res_iv, trace)


def _binary_arith(op: str, a: EpistemicValue, b: EpistemicValue) -> EpistemicValue:
    if isinstance(a, Known) and isinstance(b, Known):
        if not (_is_number(a.value) and _is_number(b.value)):
            raise TypeError(f"Unsupported operand types for {op}")
        if op == "+":
            return Known(a.value + b.value)
        if op == "-":
            return Known(a.value - b.value)
        if op == "*":
            return Known(a.value * b.value)
        if op == "/":
            return Known(a.value / b.value)

    mod_a = a.modality if isinstance(a, Neg) else Modality(0)
    mod_b = b.modality if isinstance(b, Neg) else Modality(0)
    combined_mod = mod_a | mod_b
    tr_a = a.trace if isinstance(a, Neg) else None
    tr_b = b.trace if isinstance(b, Neg) else None

    iv_a, ok_a = _as_numeric_interval(a)
    iv_b, ok_b = _as_numeric_interval(b)
    if not (ok_a and ok_b):
        trace = TraceNode.derive(op, combined_mod, (tr_a, tr_b))
        return Neg(combined_mod, UNCONSTRAINED, trace)

    assert iv_a is not None and iv_b is not None
    if op == "+":
        return _resolve_neg(combined_mod, iv_a.add(iv_b), TraceNode.derive("+", combined_mod, (tr_a, tr_b)))
    if op == "-":
        return _resolve_neg(combined_mod, iv_a.sub(iv_b), TraceNode.derive("-", combined_mod, (tr_a, tr_b)))
    if op == "*":
        return _resolve_neg(combined_mod, iv_a.mul(iv_b), TraceNode.derive("*", combined_mod, (tr_a, tr_b)))
    if op == "/":
        if iv_b.is_singleton and iv_b.lo == 0.0:
            raise ZeroDivisionError("Division by Known(0)")
        res_iv, may_div_zero = iv_a.div(iv_b)
        if may_div_zero:
            trace = TraceNode.derive("/", combined_mod, (tr_a, tr_b), note="possible_zero_division")
            return Neg(combined_mod, res_iv, trace)
        return _resolve_neg(combined_mod, res_iv, TraceNode.derive("/", combined_mod, (tr_a, tr_b)))
    raise ValueError(f"Unknown arithmetic op: {op}")


def ep_min(a: Any, b: Any) -> EpistemicValue:
    ea, eb = _coerce(a), _coerce(b)
    if isinstance(ea, Known) and isinstance(eb, Known):
        return Known(min(ea.value, eb.value))
    mod_a = ea.modality if isinstance(ea, Neg) else Modality(0)
    mod_b = eb.modality if isinstance(eb, Neg) else Modality(0)
    combined_mod = mod_a | mod_b
    trace = TraceNode.derive("min", combined_mod, (ea.trace if isinstance(ea, Neg) else None, eb.trace if isinstance(eb, Neg) else None))
    iv_a, ok_a = _as_numeric_interval(ea)
    iv_b, ok_b = _as_numeric_interval(eb)
    if not (ok_a and ok_b):
        return Neg(combined_mod, UNCONSTRAINED, trace)
    assert iv_a is not None and iv_b is not None
    return _resolve_neg(combined_mod, iv_a.min_with(iv_b), trace)


def ep_max(a: Any, b: Any) -> EpistemicValue:
    ea, eb = _coerce(a), _coerce(b)
    if isinstance(ea, Known) and isinstance(eb, Known):
        return Known(max(ea.value, eb.value))
    mod_a = ea.modality if isinstance(ea, Neg) else Modality(0)
    mod_b = eb.modality if isinstance(eb, Neg) else Modality(0)
    combined_mod = mod_a | mod_b
    trace = TraceNode.derive("max", combined_mod, (ea.trace if isinstance(ea, Neg) else None, eb.trace if isinstance(eb, Neg) else None))
    iv_a, ok_a = _as_numeric_interval(ea)
    iv_b, ok_b = _as_numeric_interval(eb)
    if not (ok_a and ok_b):
        return Neg(combined_mod, UNCONSTRAINED, trace)
    assert iv_a is not None and iv_b is not None
    return _resolve_neg(combined_mod, iv_a.max_with(iv_b), trace)


def _as_bool_domain(ev: EpistemicValue) -> tuple[BoolDomain | None, bool]:
    if isinstance(ev, Known):
        if not isinstance(ev.value, bool):
            raise TypeError(f"Expected bool value, got {type(ev.value).__name__}")
        return BoolDomain(can_be_true=ev.value, can_be_false=not ev.value), True
    assert isinstance(ev, Neg)
    if not ev.modality.is_existent_opaque:
        return None, False
    if isinstance(ev.domain, BoolDomain):
        return ev.domain, True
    if ev.domain is UNCONSTRAINED or isinstance(ev.domain, type(UNCONSTRAINED)):
        return BOOL_ANY, True
    raise TypeError(f"Non-boolean domain {ev.domain!r} cannot participate in boolean logic")


def ep_not(a: Any) -> EpistemicValue:
    ea = _coerce(a)
    if isinstance(ea, Known):
        if not isinstance(ea.value, bool):
            raise TypeError(f"Expected bool for ~, got {type(ea.value).__name__}")
        return Known(not ea.value)
    assert isinstance(ea, Neg)
    trace = TraceNode.derive("not", ea.modality, (ea.trace,))
    bd, ok = _as_bool_domain(ea)
    if not ok:
        return Neg(ea.modality, BOOL_ANY, trace)
    assert bd is not None
    return _resolve_neg(ea.modality, bd.invert(), trace)


def ep_and(a: Any, b: Any) -> EpistemicValue:
    ea, eb = _coerce(a), _coerce(b)
    if isinstance(ea, Known) and isinstance(eb, Known):
        if not (isinstance(ea.value, bool) and isinstance(eb.value, bool)):
            raise TypeError("Expected bool operands for &")
        return Known(ea.value and eb.value)
    mod = (ea.modality if isinstance(ea, Neg) else Modality(0)) | (eb.modality if isinstance(eb, Neg) else Modality(0))
    trace = TraceNode.derive("and", mod, (ea.trace if isinstance(ea, Neg) else None, eb.trace if isinstance(eb, Neg) else None))
    bd_a, ok_a = _as_bool_domain(ea)
    bd_b, ok_b = _as_bool_domain(eb)
    if not (ok_a and ok_b):
        return Neg(mod, BOOL_ANY, trace)
    assert bd_a is not None and bd_b is not None
    return _resolve_neg(mod, bd_a.and_with(bd_b), trace)


def ep_or(a: Any, b: Any) -> EpistemicValue:
    ea, eb = _coerce(a), _coerce(b)
    if isinstance(ea, Known) and isinstance(eb, Known):
        if not (isinstance(ea.value, bool) and isinstance(eb.value, bool)):
            raise TypeError("Expected bool operands for |")
        return Known(ea.value or eb.value)
    mod = (ea.modality if isinstance(ea, Neg) else Modality(0)) | (eb.modality if isinstance(eb, Neg) else Modality(0))
    trace = TraceNode.derive("or", mod, (ea.trace if isinstance(ea, Neg) else None, eb.trace if isinstance(eb, Neg) else None))
    bd_a, ok_a = _as_bool_domain(ea)
    bd_b, ok_b = _as_bool_domain(eb)
    if not (ok_a and ok_b):
        return Neg(mod, BOOL_ANY, trace)
    assert bd_a is not None and bd_b is not None
    return _resolve_neg(mod, bd_a.or_with(bd_b), trace)


def _compare(op: str, ea: EpistemicValue, eb: EpistemicValue) -> EpistemicValue:
    if isinstance(ea, Known) and isinstance(eb, Known):
        if op == "<":
            return Known(ea.value < eb.value)
        if op == "<=":
            return Known(ea.value <= eb.value)
        if op == ">":
            return Known(ea.value > eb.value)
        if op == ">=":
            return Known(ea.value >= eb.value)
        if op == "==":
            return Known(ea.value == eb.value)
        return Known(ea.value != eb.value)

    mod = (ea.modality if isinstance(ea, Neg) else Modality(0)) | (eb.modality if isinstance(eb, Neg) else Modality(0))
    trace = TraceNode.derive(op, mod, (ea.trace if isinstance(ea, Neg) else None, eb.trace if isinstance(eb, Neg) else None))

    if not mod.is_existent_opaque:
        return Neg(mod, BOOL_ANY, trace)

    # Categorical ChoiceSet equality checks
    if op in ("==", "!="):
        if isinstance(ea, Neg) and isinstance(ea.domain, ChoiceSet) and isinstance(eb, Known):
            res = ea.domain.cmp_eq(eb.value)
            if res is not None:
                return Known(res if op == "==" else not res)
            return Neg(mod, BOOL_ANY, trace)
        if isinstance(eb, Neg) and isinstance(eb.domain, ChoiceSet) and isinstance(ea, Known):
            res = eb.domain.cmp_eq(ea.value)
            if res is not None:
                return Known(res if op == "==" else not res)
            return Neg(mod, BOOL_ANY, trace)
        if isinstance(ea, Neg) and isinstance(ea.domain, ChoiceSet) and isinstance(eb, Neg) and isinstance(eb.domain, ChoiceSet):
            if ea.domain.intersect(eb.domain) is None:
                return Known(op == "!=")
            return Neg(mod, BOOL_ANY, trace)

    # Numeric Interval comparisons
    iv_a: Interval | None = None
    iv_b: Interval | None = None
    if isinstance(ea, Known) and _is_number(ea.value):
        iv_a = Interval.point(ea.value)
    elif isinstance(ea, Neg) and isinstance(ea.domain, Interval):
        iv_a = ea.domain
    if isinstance(eb, Known) and _is_number(eb.value):
        iv_b = Interval.point(eb.value)
    elif isinstance(eb, Neg) and isinstance(eb.domain, Interval):
        iv_b = eb.domain

    if iv_a is not None and iv_b is not None:
        res: bool | None = None
        if op == "<":
            res = iv_a.cmp_lt(iv_b)
        elif op == "<=":
            res = iv_a.cmp_le(iv_b)
        elif op == ">":
            res = iv_b.cmp_lt(iv_a)
        elif op == ">=":
            res = iv_b.cmp_le(iv_a)
        elif op == "==":
            res = iv_a.cmp_eq(iv_b)
        elif op == "!=":
            eq_res = iv_a.cmp_eq(iv_b)
            res = None if eq_res is None else (not eq_res)
        if res is not None:
            return Known(res)

    return Neg(mod, BOOL_ANY, trace)


def reconcile(values: Iterable[Any], *, source: str = "reconcile") -> EpistemicValue:
    """Reconcile multiple observations for the same epistemic slot.

    Implements information refinement and contradiction detection (generalizing
    Belnap 4-valued logic with interval/choice-set intersection):
    - ``UNOBSERVED`` yields to any more informative observation.
    - Agreeing ``Known`` values refine opaque absences (within consistent bounds).
    - Disagreeing ``Known`` values or disjoint bounds upgrade to ``CONFLICTED``.
    """
    items = [_coerce(v) for v in values]
    if not items:
        return unobserved(source=source, reason_code="empty_reconciliation")

    knowns = [x for x in items if isinstance(x, Known)]
    negs = [x for x in items if isinstance(x, Neg)]
    informative_negs = [n for n in negs if n.modality != Modality.UNOBSERVED]

    # Case 1: One or more concrete Known values
    if knowns:
        first_val = knowns[0].value
        all_agree = all(k == knowns[0] for k in knowns[1:])
        non_exist_negs = [n for n in informative_negs if n.modality.is_non_existent]
        opaque_negs = [n for n in informative_negs if n.modality.is_existent_opaque]

        if all_agree and not non_exist_negs:
            # Verify concrete value satisfies any opaque constraints
            contradicting = [n for n in opaque_negs if not n.domain.contains(first_val)]
            if not contradicting:
                return knowns[0]
            # Value violates an upstream bound (e.g. replica A=5, replica B=WITHHELD[10,20])
            all_traces = [n.trace for n in negs]
            all_nums = [_is_number(k.value) for k in knowns]
            dom: Domain = UNCONSTRAINED
            if all(all_nums) and all(isinstance(n.domain, Interval) for n in contradicting):
                dom = Interval.point(first_val)
                for n in contradicting:
                    assert isinstance(n.domain, Interval)
                    dom = dom.hull(n.domain)  # type: ignore[union-attr]
            return Neg(
                Modality.CONFLICTED,
                domain=dom,
                trace=TraceNode.derive("reconcile", Modality.CONFLICTED, all_traces, note="value_outside_bound"),
            )

        # Multiple disagreeing Known values OR Known colliding with non-existent
        mod = Modality.CONFLICTED
        for n in non_exist_negs:
            mod |= n.modality
        dom = UNCONSTRAINED
        unique_vals = []
        for k in knowns:
            if k.value not in unique_vals:
                unique_vals.append(k.value)
        if all(_is_number(v) for v in unique_vals):
            dom = Interval(min(unique_vals), max(unique_vals))
        elif all(isinstance(v, bool) for v in unique_vals) and len(unique_vals) > 1:
            dom = BOOL_ANY
        else:
            try:
                dom = ChoiceSet(one_of=unique_vals)
            except TypeError:
                dom = UNCONSTRAINED
        traces = [n.trace for n in negs] or [TraceNode.leaf(Modality.CONFLICTED, Origin(source, reason_code="value_conflict"))]
        return Neg(mod, domain=dom, trace=TraceNode.derive("reconcile", mod, traces, note="conflicting_observations"))

    # Case 2: Only Neg values
    active_negs = informative_negs if informative_negs else negs
    combined_mod = Modality(0)
    for n in active_negs:
        combined_mod |= n.modality
    traces = [n.trace for n in active_negs]

    # Non-existent colliding with existent-opaque is a contradiction
    has_non_exist = any(n.modality.is_non_existent for n in active_negs)
    has_opaque = any(n.modality.is_existent_opaque for n in active_negs)
    if has_non_exist and has_opaque:
        combined_mod |= Modality.CONFLICTED
        return Neg(combined_mod, UNCONSTRAINED, TraceNode.derive("reconcile", combined_mod, traces, note="existence_conflict"))

    if not combined_mod.is_existent_opaque:
        return Neg(combined_mod, UNCONSTRAINED, TraceNode.derive("reconcile", combined_mod, traces))

    # Intersect compatible constraints across existent-opaque Negs
    intervals = [n.domain for n in active_negs if isinstance(n.domain, Interval)]
    if intervals and len(intervals) + sum(1 for n in active_negs if n.domain == UNCONSTRAINED) == len(active_negs):
        cur = intervals[0]
        hull = intervals[0]
        disjoint = False
        for iv in intervals[1:]:
            hull = hull.hull(iv)
            inter = cur.intersect(iv)
            if inter is None:
                disjoint = True
            else:
                cur = inter
        if disjoint:
            combined_mod |= Modality.CONFLICTED
            return Neg(combined_mod, hull, TraceNode.derive("reconcile", combined_mod, traces, note="disjoint_intervals"))
        return _resolve_neg(combined_mod, cur, TraceNode.derive("reconcile", combined_mod, traces))

    choices = [n.domain for n in active_negs if isinstance(n.domain, ChoiceSet)]
    if choices and len(choices) + sum(1 for n in active_negs if n.domain == UNCONSTRAINED) == len(active_negs):
        cur_c = choices[0]
        hull_c = choices[0]
        disjoint_c = False
        for c in choices[1:]:
            hull_c = hull_c.hull(c)
            inter_c = cur_c.intersect(c)
            if inter_c is None:
                disjoint_c = True
            else:
                cur_c = inter_c
        if disjoint_c:
            combined_mod |= Modality.CONFLICTED
            return Neg(combined_mod, hull_c, TraceNode.derive("reconcile", combined_mod, traces, note="disjoint_choices"))
        return _resolve_neg(combined_mod, cur_c, TraceNode.derive("reconcile", combined_mod, traces))

    return Neg(combined_mod, UNCONSTRAINED, TraceNode.derive("reconcile", combined_mod, traces))
