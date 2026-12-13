"""Compare two trusted local profiler exports without running an app."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Tuple, cast


class InputError(ValueError):
    """An input is not in the expected export format."""


@dataclass(frozen=True)
class Route:
    count: int
    errors: int
    mean: float
    p95: float
    p99: float


def _load(path: Path) -> Dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as content:
            data = json.load(content)
    except (OSError, ValueError, RecursionError) as exc:
        raise InputError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise InputError(f"{path}: expected a JSON object")
    return data


def _name(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{label}: expected nonempty text")
    return value


def _int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InputError(f"{label}: expected a nonnegative integer")
    return value


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label}: expected a finite nonnegative number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise InputError(f"{label}: number is too large") from exc
    if not math.isfinite(result) or result < 0:
        raise InputError(f"{label}: expected a finite nonnegative number")
    return result


def _routes(data: Dict[str, Any], source: Path) -> Dict[Tuple[str, str], Route]:
    rows = data.get("routes")
    if not isinstance(rows, list):
        raise InputError(f"{source}: expected a dashboard export with a routes list")
    result: Dict[Tuple[str, str], Route] = {}
    for index, row in enumerate(cast(List[Any], rows), 1):
        label = f"{source}: route #{index}"
        if not isinstance(row, dict):
            raise InputError(f"{label}: expected an object")
        key = (_name(row.get("method"), label), _name(row.get("path"), label))
        count = _int(row.get("count"), label)
        errors = _int(row.get("error_count"), label)
        if errors > count or key in result:
            raise InputError(f"{label}: duplicate route or error count exceeds count")
        result[key] = Route(
            count,
            errors,
            *(
                _number(row.get(f"{metric}_duration_ms"), f"{label} {metric}")
                for metric in ("avg", "p95", "p99")
            ),
        )
    return result


def _cell(value: str) -> str:
    value = escape(" ".join(value.split()), quote=False)
    for char in "|[]*_`~!\\@":
        value = value.replace(char, f"&#{ord(char)};")
    return value


def _timing(before: float, after: float) -> str:
    delta = after - before
    percentage = f"; {delta / before:+.1%}" if before else ""
    return f"{before:.2f} → {after:.2f} ({delta:+.2f}{percentage})"


def _error_rate(route: Route) -> str:
    return f"{route.errors / route.count:.1%}" if route.count else "—"


def _route_key(value: str) -> Tuple[str, str]:
    parts = value.split(None, 1)
    if len(parts) != 2 or not parts[1].startswith("/"):
        raise argparse.ArgumentTypeError('expected a route like "POST /predict"')
    return parts[0], parts[1]


def _routes_report(
    before: Path, after: Path, route: Tuple[str, str] | None
) -> List[str]:
    raw_before, raw_after = _load(before), _load(after)
    base, candidate = _routes(raw_before, before), _routes(raw_after, after)
    if route is not None:
        if route not in base and route not in candidate:
            raise InputError(f"--route {(' '.join(route))!r} not found in either export")
        base = {route: base[route]} if route in base else {}
        candidate = {route: candidate[route]} if route in candidate else {}
    report = [
        "## Request timing",
        "",
        "Latency is in milliseconds. Mean and error rate cover all recorded "
        "requests since startup or reset; p95/p99 cover only the most recent "
        "1,000 observations per route in each worker. Errors are HTTP 4xx/5xx.",
        "Match keys are the exact exported method and path.",
        "",
    ]
    if any(
        raw_before.get(key) != raw_after.get(key)
        for key in ("enabled", "sample_rate", "slow_request_threshold_ms")
    ):
        report += ["**Caution:** The exported profiler settings differ.", ""]
    matched = [
        key
        for key in base.keys() & candidate.keys()
        if base[key].count and candidate[key].count
    ]
    matched.sort(key=lambda key: (-(candidate[key].p95 - base[key].p95), key))
    if matched:
        report += [
            "| Route | Requests | Error rate | Mean ms | p95 ms | p99 ms |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for key in matched:
            a, b = base[key], candidate[key]
            report.append(
                f"| {_cell(' '.join(key))} | {a.count} → {b.count} | "
                f"{_error_rate(a)} → {_error_rate(b)} | {_timing(a.mean, b.mean)} | "
                f"{_timing(a.p95, b.p95)} | {_timing(a.p99, b.p99)} |"
            )
    else:
        report.append("No matched routes with requests in both exports.")
    small = sorted(
        key for key in matched if min(base[key].count, candidate[key].count) <= 100
    )
    if small:
        report += [
            "",
            "**Low sample count:** At least one run recorded 100 or fewer "
            "requests for the routes below. At that count p99 is the maximum, "
            "and small p95/p99 changes may be noise. Collect more samples "
            "before drawing conclusions.",
            "",
        ]
        report += [
            f"- {_cell(' '.join(key))}: {base[key].count} → {candidate[key].count}"
            for key in small
        ]
    for name, one, other in (
        ("Baseline only", base, candidate),
        ("Candidate only", candidate, base),
    ):
        if keys := sorted(one.keys() - other.keys()):
            report += ["", f"**{name}:** " + ", ".join(_cell(" ".join(k)) for k in keys)]
    zero = sorted((base.keys() & candidate.keys()) - set(matched))
    if zero:
        report += [
            "",
            "**Insufficient samples:** "
            + ", ".join(_cell(" ".join(key)) for key in zero),
        ]
    return report


def _relative_name(path: str, root: str | None) -> str:
    path = path.replace("\\", "/")
    prefix = root.replace("\\", "/").rstrip("/") + "/" if root else ""
    offset = len(prefix) if prefix and path.startswith(prefix) else 0
    return path[offset:]


def _profile(path: Path, root: str | None) -> Tuple[int, float, Dict[str, float]]:
    data = _load(path)
    samples = _int(data.get("sample_count"), f"{path}: sample_count")
    duration = _number(data.get("duration"), f"{path}: duration")
    if "root_frame" not in data:
        raise InputError(f"{path}: missing Pyinstrument root_frame")
    pending = [data["root_frame"]] if data["root_frame"] is not None else []
    if not pending and samples:
        raise InputError(f"{path}: nonempty profile has no root frame")
    times: Dict[str, float] = defaultdict(float)
    while pending:
        frame = pending.pop()
        if not isinstance(frame, dict) or not isinstance(frame.get("children"), list):
            raise InputError(f"{path}: expected a Pyinstrument frame with children")
        label = f"{path}: frame"
        elapsed = _number(frame.get("time"), label)
        children = frame["children"]
        if not all(isinstance(child, dict) for child in children):
            raise InputError(f"{label}: expected child objects")
        # Pyinstrument emits an explicit synthetic [self] leaf when
        # there are also real child calls. That time belongs to its parent.
        children = [
            child for child in children
            if not (
                child.get("function") == "[self]"
                and child.get("file_path") == ""
                and child.get("children") == []
            )
        ]
        child_time = sum(_number(child.get("time"), label) for child in children)
        self_time = max(0.0, elapsed - child_time)
        source = frame.get("file_path") or frame.get("file_path_short") or "<unknown>"
        source = _relative_name(_name(source, label), root)
        symbol = f"{source}:{_name(frame.get('function'), label)}"
        times[symbol] += self_time
        pending.extend(children)
    return samples, duration, times


def _profile_report(
    base: Path, candidate: Path, top: int, roots: Tuple[str | None, str | None]
) -> List[str]:
    a_count, a_duration, a_times = _profile(base, roots[0])
    b_count, b_duration, b_times = _profile(candidate, roots[1])
    report = [
        "## Pyinstrument hotspots",
        "",
        f"Samples: {a_count} → {b_count}; "
        f"session seconds: {a_duration:.4f} → {b_duration:.4f}.",
        "Share is estimated self wall time divided by session duration, not CPU "
        "time. It is based on the visible exported frame tree and can include waiting.",
        "Symbols match by path and function name, not line number; repeated names "
        "within a file are aggregated. An absent frame is not proof it did no work.",
        "",
    ]
    if not a_count or not b_count or not a_duration or not b_duration:
        return report + ["Not enough profiling samples to compare hotspots."]
    symbols = a_times.keys() | b_times.keys()

    def shares(symbol: str) -> Tuple[float, float]:
        return (
            100 * a_times.get(symbol, 0.0) / a_duration,
            100 * b_times.get(symbol, 0.0) / b_duration,
        )

    ranked = sorted(
        symbols, key=lambda key: (-abs(shares(key)[1] - shares(key)[0]), key)
    )
    report += [
        "| Function | Baseline self ms / share | Candidate self ms / share | Δ pp |",
        "| --- | ---: | ---: | ---: |",
    ]
    for symbol in ranked[:top]:
        a, b = shares(symbol)
        old = (
            f"{1000 * a_times[symbol]:.1f} / {a:.2f}%"
            if symbol in a_times
            else "not sampled"
        )
        new = (
            f"{1000 * b_times[symbol]:.1f} / {b:.2f}%"
            if symbol in b_times
            else "not sampled"
        )
        delta = f"{b - a:+.2f}" if symbol in a_times and symbol in b_times else "—"
        report.append(f"| {_cell(symbol)} | {old} | {new} | {delta} |")
    return report


def _memory_report(base: Path, candidate: Path) -> List[str]:
    left, right = _load(base), _load(candidate)
    report = [
        "## Tracemalloc memory",
        "",
        "Compare snapshots taken at the same workload point. These are traced "
        "Python allocations, not RSS or native allocator memory.",
        "",
        "| Metric | Baseline bytes | Candidate bytes | Δ bytes |",
        "| --- | ---: | ---: | ---: |",
    ]
    for metric in ("current", "peak"):
        key = f"traced_memory_{metric}_bytes"
        a, b = (
            _int(left.get(key), f"{base}: {key}"),
            _int(right.get(key), f"{candidate}: {key}"),
        )
        report.append(f"| {metric.capitalize()} | {a:,} | {b:,} | {b - a:+,} |")
    return report


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser(
        "compare", help="write a Markdown performance comparison to stdout"
    )
    compare.add_argument("baseline", type=Path, help="baseline dashboard /stats JSON")
    compare.add_argument("candidate", type=Path, help="candidate dashboard /stats JSON")
    compare.add_argument(
        "--route",
        type=_route_key,
        metavar='"METHOD /path"',
        help="show one exact, case-sensitive exported method and path",
    )
    for side in ("base", "candidate"):
        compare.add_argument(
            f"--{side}-profile", type=Path, help="optional Pyinstrument JSON"
        )
        compare.add_argument(
            f"--{side}-memory", type=Path, help="optional tracemalloc snapshot JSON"
        )
        compare.add_argument(
            f"--{side}-source-root", help="strip this path prefix from profile frames"
        )
    compare.add_argument(
        "--top", type=int, default=15, help="maximum number of hotspot rows"
    )
    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error("--top must be positive")
    for kind in ("profile", "memory"):
        if bool(getattr(args, f"base_{kind}")) != bool(
            getattr(args, f"candidate_{kind}")
        ):
            parser.error(
                f"--base-{kind} and --candidate-{kind} must be provided together"
            )
    try:
        report = [
            "# Performance comparison",
            "",
            "Compare equivalent input, concurrency, warmup, and profiling settings. "
            "This is an observational report, not a statistical regression gate.",
            "",
            *_routes_report(args.baseline, args.candidate, args.route),
        ]
        if args.base_profile:
            roots = (args.base_source_root, args.candidate_source_root)
            report += [
                "",
                *_profile_report(
                    args.base_profile, args.candidate_profile, args.top, roots
                ),
            ]
        if args.base_memory:
            report += ["", *_memory_report(args.base_memory, args.candidate_memory)]
    except InputError as exc:
        print(f"fastapi-profiler: {exc}", file=sys.stderr)
        return 2
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
