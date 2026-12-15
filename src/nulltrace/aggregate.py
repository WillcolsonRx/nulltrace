"""Negative-aware streaming aggregations with exact epistemic bounds & bias detection."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

from .domain import BOOL_ANY, UNCONSTRAINED, BoolDomain, Interval
from .modality import Modality
from .provenance import Origin, TraceNode, TraceSummary
from .value import EpistemicValue, Known, Neg, _coerce, _is_number, _resolve_neg


@dataclass(frozen=True, slots=True)
class AggregateReport:
    """Result of a negative-aware aggregation over an epistemic stream."""

    op: str
    result: EpistemicValue
    observed_value: Any
    total_count: int
    eligible_count: int
    observed_count: int
    missing_count: int
    inapplicable_count: int
    confirmed_absent_count: int
    coverage: float
    bounds: tuple[float, float] | None
    bias_detected: bool
    max_possible_error: float | None
    trace_summary: TraceSummary

    def to_dict(self) -> dict[str, Any]:
        from .codec import to_dict as ev_to_dict

        b = None
        if self.bounds is not None:
            b = [
                "-inf" if self.bounds[0] == -math.inf else ("inf" if self.bounds[0] == math.inf else self.bounds[0]),
                "-inf" if self.bounds[1] == -math.inf else ("inf" if self.bounds[1] == math.inf else self.bounds[1]),
            ]
        mpe = self.max_possible_error
        if mpe is not None and not math.isfinite(mpe):
            mpe_out: Any = "inf"
        else:
            mpe_out = mpe
        return {
            "op": self.op,
            "result": ev_to_dict(self.result),
            "observed_value": self.observed_value,
            "total_count": self.total_count,
            "eligible_count": self.eligible_count,
            "observed_count": self.observed_count,
            "missing_count": self.missing_count,
            "inapplicable_count": self.inapplicable_count,
            "confirmed_absent_count": self.confirmed_absent_count,
            "coverage": self.coverage,
            "bounds": b,
            "bias_detected": self.bias_detected,
            "max_possible_error": mpe_out,
            "trace_summary": self.trace_summary.to_dict(),
        }

    def format_summary(self) -> str:
        res_str = (
            f"Known({self.result.value!r})"
            if isinstance(self.result, Known)
            else f"Neg({self.result.modality.short_label()}, domain={self.result.domain!r})"
        )
        lines = [
            f"[{self.op.upper()}] result={res_str}",
            (
                f"  counts: total={self.total_count}, eligible={self.eligible_count}, "
                f"observed={self.observed_count} ({self.coverage * 100:.1f}%), "
                f"missing={self.missing_count}, inapplicable={self.inapplicable_count}, "
                f"confirmed_absent={self.confirmed_absent_count}"
            ),
            f"  naive_observed_only={self.observed_value!r}, bounds={self.bounds!r}, bias_detected={self.bias_detected}",
        ]
        if self.trace_summary.by_modality:
            mods = ", ".join(f"{m.short_label()}:{c}" for m, c in self.trace_summary.by_modality.items())
            lines.append(f"  modalities: {mods}")
        if self.trace_summary.by_reason:
            reasons = ", ".join(f"{r}:{c}" for r, c in self.trace_summary.by_reason.items())
            lines.append(f"  reasons: {reasons}")
        return "\n".join(lines)


def _empty_aggregate_neg(
    op: str,
    inapplicable_count: int,
    confirmed_absent_count: int,
    summary: TraceSummary,
) -> AggregateReport:
    if confirmed_absent_count > 0 and inapplicable_count == 0:
        mod = Modality.CONFIRMED_ABSENT
        code = "all_confirmed_absent"
    elif inapplicable_count > 0 and confirmed_absent_count == 0:
        mod = Modality.INAPPLICABLE
        code = "all_inapplicable"
    elif inapplicable_count > 0 and confirmed_absent_count > 0:
        mod = Modality.INAPPLICABLE | Modality.CONFIRMED_ABSENT
        code = "no_eligible_observations"
    else:
        mod = Modality.UNOBSERVED
        code = "empty_stream"
    res = Neg(mod, UNCONSTRAINED, TraceNode.leaf(mod, Origin("aggregate", field=op, reason_code=code)))
    return AggregateReport(
        op=op,
        result=res,
        observed_value=None,
        total_count=summary.total_count,
        eligible_count=0,
        observed_count=0,
        missing_count=0,
        inapplicable_count=inapplicable_count,
        confirmed_absent_count=confirmed_absent_count,
        coverage=1.0 if summary.total_count > 0 else 0.0,
        bounds=None,
        bias_detected=False,
        max_possible_error=None,
        trace_summary=summary,
    )


def _summarize_numeric(
    op: str,
    values: Iterable[Any],
    *,
    confirmed_absent_as_zero: bool = False,
) -> AggregateReport:
    summary = TraceSummary()
    obs_count = 0
    obs_sum = 0.0
    obs_min = math.inf
    obs_max = -math.inf
    all_obs_int = True

    miss_count = 0
    inapp_count = 0
    conf_abs_count = 0
    miss_sum_lo = 0.0
    miss_sum_hi = 0.0
    miss_min_lo = math.inf
    miss_min_hi = math.inf
    miss_max_lo = -math.inf
    miss_max_hi = -math.inf
    all_miss_int = True
    combined_mod = Modality(0)

    for raw in values:
        ev = _coerce(raw)
        if isinstance(ev, Known):
            if not _is_number(ev.value):
                raise TypeError(f"Expected numeric value in {op}, got {type(ev.value).__name__}")
            summary.record_present()
            v = float(ev.value)
            obs_count += 1
            obs_sum += v
            if v < obs_min:
                obs_min = v
            if v > obs_max:
                obs_max = v
            if not isinstance(ev.value, int):
                all_obs_int = False
            continue

        assert isinstance(ev, Neg)
        summary.record_absent(ev.modality, ev.trace)

        if ev.modality.is_inapplicable:
            inapp_count += 1
            continue
        if ev.modality.is_confirmed_absent and not ev.modality.is_existent_opaque:
            if confirmed_absent_as_zero:
                obs_count += 1
                if 0.0 < obs_min:
                    obs_min = 0.0
                if 0.0 > obs_max:
                    obs_max = 0.0
            else:
                conf_abs_count += 1
            continue
        if not ev.modality.is_existent_opaque:
            # Mixed non-existent + opaque: treat as opaque missingness on domain, flag combined modality
            miss_count += 1
            combined_mod |= ev.modality
            miss_sum_lo = -math.inf
            miss_sum_hi = math.inf
            miss_min_lo = -math.inf
            miss_min_hi = min(miss_min_hi, math.inf)
            miss_max_lo = max(miss_max_lo, -math.inf)
            miss_max_hi = math.inf
            all_miss_int = False
            continue

        miss_count += 1
        combined_mod |= ev.modality
        if isinstance(ev.domain, Interval):
            iv = ev.domain
            miss_sum_lo += iv.lo
            miss_sum_hi += iv.hi
            if iv.lo < miss_min_lo:
                miss_min_lo = iv.lo
            if iv.hi < miss_min_hi:
                miss_min_hi = iv.hi
            if iv.lo > miss_max_lo:
                miss_max_lo = iv.lo
            if iv.hi > miss_max_hi:
                miss_max_hi = iv.hi
            if not iv.integer_only:
                all_miss_int = False
        elif ev.domain is UNCONSTRAINED or isinstance(ev.domain, type(UNCONSTRAINED)):
            miss_sum_lo = -math.inf
            miss_sum_hi = math.inf
            miss_min_lo = -math.inf
            miss_max_hi = math.inf
            all_miss_int = False
        else:
            raise TypeError(f"Non-numeric domain {ev.domain!r} in {op}")

    eligible = obs_count + miss_count
    if eligible == 0:
        return _empty_aggregate_neg(op, inapp_count, conf_abs_count, summary)

    coverage = obs_count / eligible
    int_flag = all_obs_int and all_miss_int and op in ("sum", "min", "max")

    if op == "sum":
        obs_val = (int(obs_sum) if all_obs_int else obs_sum) if obs_count > 0 else None
        lo = obs_sum + miss_sum_lo
        hi = obs_sum + miss_sum_hi
    elif op == "mean":
        obs_val = (obs_sum / obs_count) if obs_count > 0 else None
        lo = (obs_sum + miss_sum_lo) / eligible
        hi = (obs_sum + miss_sum_hi) / eligible
    elif op == "min":
        obs_val = (int(obs_min) if all_obs_int else obs_min) if obs_count > 0 else None
        lo = min(obs_min, miss_min_lo) if obs_count > 0 else miss_min_lo
        hi = min(obs_min, miss_min_hi) if obs_count > 0 else miss_min_hi
    elif op == "max":
        obs_val = (int(obs_max) if all_obs_int else obs_max) if obs_count > 0 else None
        lo = max(obs_max, miss_max_lo) if obs_count > 0 else miss_max_lo
        hi = max(obs_max, miss_max_hi) if obs_count > 0 else miss_max_hi
    else:
        raise ValueError(f"Unknown numeric aggregate op: {op}")

    if miss_count == 0:
        assert obs_val is not None
        return AggregateReport(
            op=op,
            result=Known(obs_val),
            observed_value=obs_val,
            total_count=summary.total_count,
            eligible_count=eligible,
            observed_count=obs_count,
            missing_count=0,
            inapplicable_count=inapp_count,
            confirmed_absent_count=conf_abs_count,
            coverage=1.0,
            bounds=(float(obs_val), float(obs_val)),
            bias_detected=False,
            max_possible_error=0.0,
            trace_summary=summary,
        )

    iv_res = Interval(lo, hi, integer_only=int_flag)
    trace = TraceNode.derive(f"n_{op}", combined_mod, summary.witnesses)
    res_ev = _resolve_neg(combined_mod, iv_res, trace)

    bias_detected = False
    max_err: float | None = None
    if obs_val is not None:
        bias_detected = bool(obs_val < lo or obs_val > hi)
        if math.isfinite(lo) and math.isfinite(hi):
            max_err = max(abs(obs_val - lo), abs(hi - obs_val))
        else:
            max_err = math.inf

    return AggregateReport(
        op=op,
        result=res_ev,
        observed_value=obs_val,
        total_count=summary.total_count,
        eligible_count=eligible,
        observed_count=obs_count,
        missing_count=miss_count,
        inapplicable_count=inapp_count,
        confirmed_absent_count=conf_abs_count,
        coverage=coverage,
        bounds=(lo, hi),
        bias_detected=bias_detected,
        max_possible_error=max_err,
        trace_summary=summary,
    )


def n_sum(values: Iterable[Any], *, confirmed_absent_as_zero: bool = False) -> AggregateReport:
    return _summarize_numeric("sum", values, confirmed_absent_as_zero=confirmed_absent_as_zero)


def n_mean(values: Iterable[Any], *, confirmed_absent_as_zero: bool = False) -> AggregateReport:
    return _summarize_numeric("mean", values, confirmed_absent_as_zero=confirmed_absent_as_zero)


def n_min(values: Iterable[Any], *, confirmed_absent_as_zero: bool = False) -> AggregateReport:
    return _summarize_numeric("min", values, confirmed_absent_as_zero=confirmed_absent_as_zero)


def n_max(values: Iterable[Any], *, confirmed_absent_as_zero: bool = False) -> AggregateReport:
    return _summarize_numeric("max", values, confirmed_absent_as_zero=confirmed_absent_as_zero)


def n_count(values: Iterable[Any]) -> AggregateReport:
    """Count present values while bounding existent-opaque absences in [obs, obs + missing]."""
    summary = TraceSummary()
    obs_count = 0
    miss_count = 0
    inapp_count = 0
    conf_abs_count = 0
    combined_mod = Modality(0)

    for raw in values:
        ev = _coerce(raw)
        if isinstance(ev, Known):
            summary.record_present()
            obs_count += 1
        else:
            assert isinstance(ev, Neg)
            summary.record_absent(ev.modality, ev.trace)
            if ev.modality.is_inapplicable:
                inapp_count += 1
            elif ev.modality.is_confirmed_absent and not ev.modality.is_existent_opaque:
                conf_abs_count += 1
            else:
                miss_count += 1
                combined_mod |= ev.modality

    eligible = obs_count + miss_count
    lo = float(obs_count)
    hi = float(obs_count + miss_count)
    if miss_count == 0:
        res: EpistemicValue = Known(obs_count)
    else:
        iv = Interval(lo, hi, integer_only=True)
        res = Neg(combined_mod, iv, TraceNode.derive("n_count", combined_mod, summary.witnesses))

    coverage = (obs_count / eligible) if eligible > 0 else 1.0
    return AggregateReport(
        op="count",
        result=res,
        observed_value=obs_count,
        total_count=summary.total_count,
        eligible_count=eligible,
        observed_count=obs_count,
        missing_count=miss_count,
        inapplicable_count=inapp_count,
        confirmed_absent_count=conf_abs_count,
        coverage=coverage,
        bounds=(lo, hi),
        bias_detected=miss_count > 0,
        max_possible_error=float(miss_count),
        trace_summary=summary,
    )


def n_count_true(values: Iterable[Any]) -> AggregateReport:
    """Count True booleans while bounding indeterminate predicates in [true, true + missing]."""
    summary = TraceSummary()
    true_count = 0
    false_count = 0
    miss_count = 0
    inapp_count = 0
    conf_abs_count = 0
    combined_mod = Modality(0)

    for raw in values:
        ev = _coerce(raw)
        if isinstance(ev, Known):
            if not isinstance(ev.value, bool):
                raise TypeError(f"Expected bool in n_count_true, got {type(ev.value).__name__}")
            summary.record_present()
            if ev.value:
                true_count += 1
            else:
                false_count += 1
        else:
            assert isinstance(ev, Neg)
            summary.record_absent(ev.modality, ev.trace)
            if ev.modality.is_inapplicable:
                inapp_count += 1
            elif ev.modality.is_confirmed_absent and not ev.modality.is_existent_opaque:
                conf_abs_count += 1
            else:
                miss_count += 1
                combined_mod |= ev.modality

    obs_count = true_count + false_count
    eligible = obs_count + miss_count
    lo = float(true_count)
    hi = float(true_count + miss_count)
    if miss_count == 0:
        res: EpistemicValue = Known(true_count)
    else:
        iv = Interval(lo, hi, integer_only=True)
        res = Neg(combined_mod, iv, TraceNode.derive("n_count_true", combined_mod, summary.witnesses))

    coverage = (obs_count / eligible) if eligible > 0 else 1.0
    return AggregateReport(
        op="count_true",
        result=res,
        observed_value=true_count,
        total_count=summary.total_count,
        eligible_count=eligible,
        observed_count=obs_count,
        missing_count=miss_count,
        inapplicable_count=inapp_count,
        confirmed_absent_count=conf_abs_count,
        coverage=coverage,
        bounds=(lo, hi),
        bias_detected=miss_count > 0,
        max_possible_error=float(miss_count),
        trace_summary=summary,
    )


def _bool_aggregate(op: str, values: Iterable[Any]) -> AggregateReport:
    summary = TraceSummary()
    obs_count = 0
    saw_true = False
    saw_false = False
    miss_count = 0
    inapp_count = 0
    conf_abs_count = 0
    combined_mod = Modality(0)

    for raw in values:
        ev = _coerce(raw)
        if isinstance(ev, Known):
            if not isinstance(ev.value, bool):
                raise TypeError(f"Expected bool in {op}, got {type(ev.value).__name__}")
            summary.record_present()
            obs_count += 1
            if ev.value:
                saw_true = True
            else:
                saw_false = True
        else:
            assert isinstance(ev, Neg)
            summary.record_absent(ev.modality, ev.trace)
            if ev.modality.is_inapplicable:
                inapp_count += 1
            elif ev.modality.is_confirmed_absent and not ev.modality.is_existent_opaque:
                conf_abs_count += 1
            else:
                miss_count += 1
                combined_mod |= ev.modality

    eligible = obs_count + miss_count
    if eligible == 0:
        return _empty_aggregate_neg(op, inapp_count, conf_abs_count, summary)

    if op == "any":
        obs_val = saw_true if obs_count > 0 else None
        if saw_true:
            res: EpistemicValue = Known(True)
        elif miss_count == 0:
            res = Known(False)
        else:
            res = Neg(combined_mod, BOOL_ANY, TraceNode.derive("n_any", combined_mod, summary.witnesses))
    elif op == "all":
        obs_val = (not saw_false) if obs_count > 0 else None
        if saw_false:
            res = Known(False)
        elif miss_count == 0:
            res = Known(True)
        else:
            res = Neg(combined_mod, BOOL_ANY, TraceNode.derive("n_all", combined_mod, summary.witnesses))
    else:
        raise ValueError(f"Unknown boolean aggregate op: {op}")

    return AggregateReport(
        op=op,
        result=res,
        observed_value=obs_val,
        total_count=summary.total_count,
        eligible_count=eligible,
        observed_count=obs_count,
        missing_count=miss_count,
        inapplicable_count=inapp_count,
        confirmed_absent_count=conf_abs_count,
        coverage=obs_count / eligible,
        bounds=None,
        bias_detected=isinstance(res, Neg),
        max_possible_error=None,
        trace_summary=summary,
    )


def n_any(values: Iterable[Any]) -> AggregateReport:
    return _bool_aggregate("any", values)


def n_all(values: Iterable[Any]) -> AggregateReport:
    return _bool_aggregate("all", values)
