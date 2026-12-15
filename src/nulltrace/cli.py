"""Lightweight CLI for Negative Information analysis over JSON/JSONL streams."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, TextIO

from .aggregate import n_count, n_max, n_mean, n_min, n_sum
from .codec import from_dict, to_json
from .expect import SequenceExpectation
from .value import EpistemicValue, lift, reconcile


def _read_stream(path: str) -> TextIO:
    if path == "-":
        return sys.stdin
    return open(path, "r", encoding="utf-8")


def _load_jsonl(path: str) -> list[Any]:
    with _read_stream(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _cmd_summarize(args: argparse.Namespace) -> int:
    rows = _load_jsonl(args.input)
    vals: list[EpistemicValue] = []
    for row in rows:
        raw = row[args.field] if (isinstance(row, dict) and args.field in row) else None
        ev = from_dict(raw)
        vals.append(ev if isinstance(ev, EpistemicValue) else lift(ev, source=args.field, field=args.field))

    ops = {"mean": n_mean, "sum": n_sum, "min": n_min, "max": n_max, "count": n_count}
    report = ops[args.op](vals)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(report.format_summary())
    return 0


def _cmd_diff_seq(args: argparse.Namespace) -> int:
    rows = _load_jsonl(args.input)
    key_fn = (lambda r: int(r[args.field])) if args.field else (lambda r: int(r))
    exp = SequenceExpectation(start=args.start, end=args.end, key_fn=key_fn, horizon=args.horizon)
    materialized = exp.materialize(rows)
    if args.json:
        print(to_json({str(k): v for k, v in materialized.items()}, indent=2))
    else:
        present = sum(1 for v in materialized.values() if v.is_present)
        counts: dict[str, int] = {}
        for v in materialized.values():
            if v.is_absent:
                lbl = v.modality.short_label()  # type: ignore[attr-defined]
                counts[lbl] = counts.get(lbl, 0) + 1
        print(f"Sequence [{args.start}..{args.end}] (horizon={args.horizon}): present={present}, absent={counts}")
        for k, v in materialized.items():
            if v.is_absent:
                print(f"  seq={k}: {v.modality.short_label()} ({v.explain()})")  # type: ignore[attr-defined]
    return 0


def _cmd_reconcile(args: argparse.Namespace) -> int:
    with _read_stream(args.input) as fh:
        payload = json.load(fh)
    vals = [from_dict(item) for item in payload]
    res = reconcile(vals)
    if args.json:
        print(to_json(res, indent=2))
    else:
        print(repr(res))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nulltrace", description="Negative Information Engineering CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sum = sub.add_parser("summarize", help="Aggregate a JSONL field with epistemic bounds & bias detection")
    p_sum.add_argument("input", help="JSONL file path or '-' for stdin")
    p_sum.add_argument("--field", required=True, help="Field name to aggregate")
    p_sum.add_argument("--op", choices=("mean", "sum", "min", "max", "count"), default="mean")
    p_sum.add_argument("--json", action="store_true", help="Output JSON")
    p_sum.set_defaults(func=_cmd_summarize)

    p_seq = sub.add_parser("diff-seq", help="Materialize sequence gaps into typed Neg traces")
    p_seq.add_argument("input", help="JSONL file path or '-' for stdin")
    p_seq.add_argument("--start", type=int, required=True)
    p_seq.add_argument("--end", type=int, required=True)
    p_seq.add_argument("--horizon", type=int, default=None)
    p_seq.add_argument("--field", default=None, help="JSON field containing integer sequence ID")
    p_seq.add_argument("--json", action="store_true", help="Output JSON")
    p_seq.set_defaults(func=_cmd_diff_seq)

    p_rec = sub.add_parser("reconcile", help="Reconcile a JSON array of epistemic observations")
    p_rec.add_argument("input", help="JSON file path or '-' for stdin")
    p_rec.add_argument("--json", action="store_true", help="Output JSON")
    p_rec.set_defaults(func=_cmd_reconcile)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
