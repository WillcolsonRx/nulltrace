"""Structural, temporal, and causal absence materialization.

Turns silent omissions (omitted record fields, sequence gaps, missed
heartbeats, dropped causal follow-ups) into first-class typed `Neg` traces
while distinguishing confirmed absence from collector blind spots and
inapplicable conditional expectations.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

from .domain import UNCONSTRAINED, Domain, Interval
from .modality import Modality
from .provenance import Origin, TraceNode
from .value import EpistemicValue, Known, Neg, lift, neg


def _in_any_window(ts: float, windows: Sequence[tuple[float, float]] | None) -> bool:
    if windows is None:
        return True
    return any(lo <= ts <= hi for lo, hi in windows)


def _window_covers(lo: float, hi: float, windows: Sequence[tuple[float, float]] | None) -> bool:
    if windows is None:
        return True
    return any(w_lo <= lo and hi <= w_hi for w_lo, w_hi in windows)


@dataclass(frozen=True, slots=True)
class FieldExpectation:
    """Declarative expectation for a record field with conditional applicability."""

    field: str
    required_when: Callable[[Mapping[str, Any]], bool] | None = None
    redacted_when: Callable[[Mapping[str, Any]], bool] | None = None
    domain: Domain = UNCONSTRAINED
    missing_modality: Modality = Modality.UNOBSERVED
    inapplicable_reason: str = "condition_not_met"
    redacted_reason: str = "policy_redacted"
    missing_reason: str = "field_omitted"
    null_as_inapplicable: bool = True
    sentinels: dict[Any, tuple[Modality, str]] | None = None

    def evaluate(self, record: Mapping[str, Any], *, source: str = "record") -> EpistemicValue:
        is_applicable = True if self.required_when is None else bool(self.required_when(record))
        is_redacted = False if self.redacted_when is None else bool(self.redacted_when(record))

        if self.field in record:
            raw = record[self.field]
            if isinstance(raw, EpistemicValue):
                return raw
            is_raw_null = raw is None or (isinstance(raw, float) and math.isnan(raw))
            if not is_raw_null and not (self.sentinels and raw in self.sentinels):
                return Known(raw)
            if not is_applicable and self.null_as_inapplicable:
                return Neg(
                    Modality.INAPPLICABLE,
                    UNCONSTRAINED,
                    TraceNode.leaf(
                        Modality.INAPPLICABLE,
                        Origin(source, field=self.field, reason_code=self.inapplicable_reason, stage="expectation"),
                    ),
                )
            if is_redacted:
                return neg(
                    Modality.WITHHELD,
                    source=source,
                    field=self.field,
                    reason_code=self.redacted_reason,
                    stage="expectation",
                    domain=self.domain,
                )
            return lift(
                raw,
                source=source,
                field=self.field,
                null_modality=self.missing_modality,
                null_reason=self.missing_reason,
                sentinels=self.sentinels,
            )

        if not is_applicable:
            return Neg(
                Modality.INAPPLICABLE,
                UNCONSTRAINED,
                TraceNode.leaf(
                    Modality.INAPPLICABLE,
                    Origin(source, field=self.field, reason_code=self.inapplicable_reason, stage="expectation"),
                ),
            )
        if is_redacted:
            return neg(
                Modality.WITHHELD,
                source=source,
                field=self.field,
                reason_code=self.redacted_reason,
                stage="expectation",
                domain=self.domain,
            )
        return neg(
            self.missing_modality,
            source=source,
            field=self.field,
            reason_code=self.missing_reason,
            stage="expectation",
            domain=self.domain,
        )


@dataclass(frozen=True, slots=True)
class SequenceExpectation:
    """Materialize interior gaps (`LOST`) vs checkpointed tail vs beyond-horizon (`UNOBSERVED`)."""

    start: int
    end: int
    key_fn: Callable[[Any], int] = lambda x: int(x)
    source: str = "sequence"
    horizon: int | None = None
    confirmed_tail_modality: Modality = Modality.CONFIRMED_ABSENT

    def materialize(self, observed: Iterable[Any]) -> dict[int, EpistemicValue]:
        present: dict[int, Any] = {}
        max_obs: int | None = None
        for item in observed:
            k = self.key_fn(item)
            present[k] = item
            if max_obs is None or k > max_obs:
                max_obs = k

        out: dict[int, EpistemicValue] = {}
        for seq_id in range(self.start, self.end + 1):
            if seq_id in present:
                val = present[seq_id]
                out[seq_id] = val if isinstance(val, EpistemicValue) else Known(val)
                continue
            if max_obs is not None and seq_id < max_obs:
                out[seq_id] = neg(
                    Modality.LOST,
                    source=self.source,
                    field=f"seq[{seq_id}]",
                    reason_code="sequence_gap_interior",
                    stage="expectation",
                )
            elif self.horizon is not None and seq_id <= self.horizon:
                out[seq_id] = Neg(
                    self.confirmed_tail_modality,
                    UNCONSTRAINED,
                    TraceNode.leaf(
                        self.confirmed_tail_modality,
                        Origin(
                            self.source,
                            field=f"seq[{seq_id}]",
                            reason_code="missing_before_horizon",
                            stage="expectation",
                        ),
                    ),
                )
            else:
                out[seq_id] = neg(
                    Modality.UNOBSERVED,
                    source=self.source,
                    field=f"seq[{seq_id}]",
                    reason_code="beyond_observation_horizon",
                    stage="expectation",
                )
        return out


@dataclass(frozen=True, slots=True)
class HeartbeatExpectation:
    """Distinguish confirmed missed heartbeats from collector blind spots."""

    start: float
    end: float
    interval: float
    tolerance: float = 0.0
    ts_fn: Callable[[Any], float] = lambda x: float(x)
    active_windows: tuple[tuple[float, float], ...] | None = None
    horizon: float | None = None
    source: str = "heartbeat"

    def materialize(self, observed: Iterable[Any]) -> list[tuple[float, EpistemicValue]]:
        if self.interval <= 0:
            raise ValueError("Heartbeat interval must be positive")
        if self.tolerance < 0:
            raise ValueError("Heartbeat tolerance must be non-negative")

        pairs = sorted(((self.ts_fn(item), item) for item in observed), key=lambda p: p[0])
        timestamps = [p[0] for p in pairs]

        out: list[tuple[float, EpistemicValue]] = []
        tick = self.start
        step = 0
        while tick <= self.end + 1e-9:
            lo = tick - self.tolerance
            hi = tick + self.tolerance
            idx = bisect.bisect_left(timestamps, lo)
            matched: Any = None
            best_dist = math.inf
            j = idx
            while j < len(timestamps) and timestamps[j] <= hi:
                dist = abs(timestamps[j] - tick)
                if dist < best_dist:
                    best_dist = dist
                    matched = pairs[j][1]
                j += 1

            if matched is not None:
                val = matched if isinstance(matched, EpistemicValue) else Known(matched)
                out.append((tick, val))
            elif self.horizon is not None and tick > self.horizon:
                out.append(
                    (
                        tick,
                        neg(
                            Modality.UNOBSERVED,
                            source=self.source,
                            field=f"tick@{tick:g}",
                            reason_code="beyond_horizon",
                            stage="expectation",
                        ),
                    )
                )
            elif not _in_any_window(tick, self.active_windows):
                out.append(
                    (
                        tick,
                        neg(
                            Modality.UNOBSERVED,
                            source=self.source,
                            field=f"tick@{tick:g}",
                            reason_code="collector_blind_spot",
                            stage="expectation",
                        ),
                    )
                )
            else:
                out.append(
                    (
                        tick,
                        Neg(
                            Modality.CONFIRMED_ABSENT,
                            UNCONSTRAINED,
                            TraceNode.leaf(
                                Modality.CONFIRMED_ABSENT,
                                Origin(
                                    self.source,
                                    field=f"tick@{tick:g}",
                                    reason_code="missed_heartbeat_in_active_window",
                                    stage="expectation",
                                ),
                            ),
                        ),
                    )
                )
            step += 1
            tick = self.start + step * self.interval
        return out


@dataclass(frozen=True, slots=True)
class CausalPairExpectation:
    """Detect lost follow-ups vs in-flight vs blind spots, producing bounded latencies."""

    trigger_pred: Callable[[Any], bool]
    follow_up_pred: Callable[[Any], bool]
    key_fn: Callable[[Any], Any]
    ts_fn: Callable[[Any], float]
    deadline: float
    horizon: float
    active_windows: tuple[tuple[float, float], ...] | None = None
    source: str = "causal_pair"

    def materialize_latencies(self, events: Iterable[Any]) -> list[tuple[Any, EpistemicValue]]:
        triggers: list[tuple[Any, float]] = []
        follow_ups: dict[Any, list[float]] = defaultdict(list)

        for ev in events:
            if self.follow_up_pred(ev):
                follow_ups[self.key_fn(ev)].append(self.ts_fn(ev))
            if self.trigger_pred(ev):
                triggers.append((self.key_fn(ev), self.ts_fn(ev)))

        for k in follow_ups:
            follow_ups[k].sort()

        results: list[tuple[Any, EpistemicValue]] = []
        for key, t0 in triggers:
            cands = follow_ups.get(key, ())
            idx = bisect.bisect_left(cands, t0)
            if idx < len(cands) and cands[idx] <= t0 + self.deadline:
                results.append((key, Known(cands[idx] - t0)))
            elif t0 + self.deadline > self.horizon:
                # Still in-flight: if it completes after horizon, latency >= horizon - t0
                lower = max(0.0, self.horizon - t0)
                results.append(
                    (
                        key,
                        neg(
                            Modality.UNOBSERVED,
                            source=self.source,
                            field=str(key),
                            reason_code="in_flight_within_deadline",
                            stage="expectation",
                            domain=Interval(lower, math.inf),
                        ),
                    )
                )
            elif not _window_covers(t0, t0 + self.deadline, self.active_windows):
                results.append(
                    (
                        key,
                        neg(
                            Modality.UNOBSERVED,
                            source=self.source,
                            field=str(key),
                            reason_code="collector_blind_spot_during_window",
                            stage="expectation",
                            domain=Interval(0.0, math.inf),
                        ),
                    )
                )
            else:
                # Deadline expired within active healthy collector window -> LOST (with lower bound >= deadline)
                results.append(
                    (
                        key,
                        neg(
                            Modality.LOST,
                            source=self.source,
                            field=str(key),
                            reason_code="follow_up_missed_deadline",
                            stage="expectation",
                            domain=Interval(self.deadline, math.inf),
                        ),
                    )
                )
        return results
