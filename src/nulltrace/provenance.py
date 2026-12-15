"""Persistent, O(1)-construction causal provenance DAG and streaming summaries."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from .modality import Modality


class Origin:
    """Immutable metadata identifying where and why an atomic absence originated."""

    __slots__ = ("source", "field", "reason_code", "stage", "detail")

    def __init__(
        self,
        source: str,
        *,
        field: str | None = None,
        reason_code: str = "unspecified",
        stage: str | None = None,
        detail: str | None = None,
    ) -> None:
        self.source = source
        self.field = field
        self.reason_code = reason_code
        self.stage = stage
        self.detail = detail

    def label(self) -> str:
        loc = f"{self.source}.{self.field}" if self.field else self.source
        return f"{loc}[{self.reason_code}]"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"source": self.source, "reason_code": self.reason_code}
        if self.field is not None:
            out["field"] = self.field
        if self.stage is not None:
            out["stage"] = self.stage
        if self.detail is not None:
            out["detail"] = self.detail
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Origin:
        return cls(
            source=data["source"],
            field=data.get("field"),
            reason_code=data.get("reason_code", "unspecified"),
            stage=data.get("stage"),
            detail=data.get("detail"),
        )

    def __repr__(self) -> str:
        return (
            f"Origin(source={self.source!r}, field={self.field!r}, "
            f"reason_code={self.reason_code!r}, stage={self.stage!r})"
        )

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, Origin)
            and self.source == other.source
            and self.field == other.field
            and self.reason_code == other.reason_code
            and self.stage == other.stage
            and self.detail == other.detail
        )

    def __hash__(self) -> int:
        return hash((self.source, self.field, self.reason_code, self.stage, self.detail))


class TraceNode:
    """Immutable persistent DAG node for causal absence provenance."""

    __slots__ = ("op", "modality", "origin", "children", "note")

    def __init__(
        self,
        op: str,
        modality: Modality,
        *,
        origin: Origin | None = None,
        children: tuple[TraceNode, ...] = (),
        note: str | None = None,
    ) -> None:
        self.op = op
        self.modality = modality
        self.origin = origin
        self.children = children
        self.note = note

    @classmethod
    def leaf(
        cls,
        modality: Modality,
        origin: Origin | None = None,
        *,
        note: str | None = None,
    ) -> TraceNode:
        return cls("leaf", modality, origin=origin, children=(), note=note)

    @classmethod
    def derive(
        cls,
        op: str,
        modality: Modality,
        children: Iterable[TraceNode | None],
        *,
        note: str | None = None,
    ) -> TraceNode:
        real_children = tuple(c for c in children if c is not None)
        return cls(op, modality, origin=None, children=real_children, note=note)

    def roots(self) -> tuple[TraceNode, ...]:
        """Collect unique leaf nodes via iterative DFS (diamond-DAG-safe)."""
        if not self.children:
            return (self,)
        seen: set[int] = set()
        stack: list[TraceNode] = [self]
        leaves: list[TraceNode] = []
        while stack:
            node = stack.pop()
            nid = id(node)
            if nid in seen:
                continue
            seen.add(nid)
            if not node.children:
                leaves.append(node)
            else:
                for child in reversed(node.children):
                    stack.append(child)
        return tuple(leaves)

    def modality_counts(self) -> dict[Modality, int]:
        counts: Counter[Modality] = Counter()
        for leaf in self.roots():
            for atom in leaf.modality.atoms():
                counts[atom] += 1
        return dict(counts)

    def reason_counts(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        for leaf in self.roots():
            code = leaf.origin.reason_code if leaf.origin else "unspecified"
            counts[code] += 1
        return dict(counts)

    def explain(self) -> str:
        """Render a concise, deduplicated causal explanation."""
        leaves = self.roots()
        parts: list[str] = []
        for leaf in leaves:
            mod = leaf.modality.short_label()
            loc = leaf.origin.label() if leaf.origin else "anonymous"
            extra = f" ({leaf.note})" if leaf.note else ""
            parts.append(f"{mod}@{loc}{extra}")
        suffix = f" [note={self.note}]" if self.note and self.children else ""
        if self.op == "leaf" and len(parts) == 1:
            return parts[0]
        return f"{self.op}({', '.join(parts)}){suffix}"

    def to_dict(self) -> dict[str, Any]:
        """Serialize DAG as a flat deduplicated node table."""
        id_map: dict[int, int] = {}
        nodes_out: list[dict[str, Any]] = []

        def visit(node: TraceNode) -> int:
            nid = id(node)
            if nid in id_map:
                return id_map[nid]
            child_ids = [visit(c) for c in node.children]
            idx = len(nodes_out)
            id_map[nid] = idx
            entry: dict[str, Any] = {
                "op": node.op,
                "modality": list(node.modality.to_names()),
                "children": child_ids,
            }
            if node.origin is not None:
                entry["origin"] = node.origin.to_dict()
            if node.note is not None:
                entry["note"] = node.note
            nodes_out.append(entry)
            return idx

        root_idx = visit(self)
        return {"root": root_idx, "nodes": nodes_out}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TraceNode:
        raw_nodes = data["nodes"]
        built: list[TraceNode] = []
        for item in raw_nodes:
            origin = Origin.from_dict(item["origin"]) if "origin" in item else None
            children = tuple(built[idx] for idx in item.get("children", ()))
            built.append(
                cls(
                    op=item["op"],
                    modality=Modality.from_names(item["modality"]),
                    origin=origin,
                    children=children,
                    note=item.get("note"),
                )
            )
        return built[data["root"]]

    def __repr__(self) -> str:
        return f"TraceNode(op={self.op!r}, modality={self.modality.short_label()!r}, roots={len(self.roots())})"


class TraceSummary:
    """Streaming O(unique causes) provenance summary for N-element aggregations."""

    __slots__ = (
        "total_count",
        "present_count",
        "by_modality",
        "by_reason",
        "by_source",
        "witnesses",
        "_max_witnesses",
        "_witness_keys",
    )

    def __init__(self, max_witnesses: int = 16) -> None:
        self.total_count: int = 0
        self.present_count: int = 0
        self.by_modality: Counter[Modality] = Counter()
        self.by_reason: Counter[str] = Counter()
        self.by_source: Counter[str] = Counter()
        self.witnesses: list[TraceNode] = []
        self._max_witnesses = max_witnesses
        self._witness_keys: set[tuple[str, str, str]] = set()

    def record_present(self) -> None:
        self.total_count += 1
        self.present_count += 1

    def record_absent(self, modality: Modality, trace: TraceNode | None) -> None:
        self.total_count += 1
        for atom in modality.atoms():
            self.by_modality[atom] += 1
        if trace is None:
            self.by_reason["unspecified"] += 1
            self.by_source["anonymous"] += 1
            return
        leaves = trace.roots()
        if not leaves:
            self.by_reason["unspecified"] += 1
            self.by_source["anonymous"] += 1
            return
        if len(leaves) == 1:
            leaf = leaves[0]
            reason = leaf.origin.reason_code if leaf.origin else "unspecified"
            source = leaf.origin.source if leaf.origin else "anonymous"
            self.by_reason[reason] += 1
            self.by_source[source] += 1
            if len(self.witnesses) < self._max_witnesses:
                key = (modality.short_label(), source, reason)
                if key not in self._witness_keys:
                    self._witness_keys.add(key)
                    self.witnesses.append(leaf)
            return
        seen_reasons: set[str] = set()
        seen_sources: set[str] = set()
        for leaf in leaves:
            reason = leaf.origin.reason_code if leaf.origin else "unspecified"
            source = leaf.origin.source if leaf.origin else "anonymous"
            seen_reasons.add(reason)
            seen_sources.add(source)
            if len(self.witnesses) < self._max_witnesses:
                key = (modality.short_label(), source, reason)
                if key not in self._witness_keys:
                    self._witness_keys.add(key)
                    self.witnesses.append(leaf)
        for r in seen_reasons:
            self.by_reason[r] += 1
        for s in seen_sources:
            self.by_source[s] += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_count": self.total_count,
            "present_count": self.present_count,
            "by_modality": {m.short_label(): c for m, c in self.by_modality.items()},
            "by_reason": dict(self.by_reason),
            "by_source": dict(self.by_source),
            "witnesses": [w.explain() for w in self.witnesses],
        }
