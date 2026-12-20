#!/usr/bin/env python3
"""Exhaust small coordinated vertical lifts of q=89 Singer columns."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import signal
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognition.math_discovery.storage import atomic_write  # noqa: E402
from scripts.diagnostics.search_heterogeneous_difference_bases import (  # noqa: E402
    DEFAULT_WINDOW,
    HEIGHTS,
    MODULUS,
    TARGET_COVERAGE,
    basis_sha256,
    coverage_profile,
    exact_candidate_record,
    incumbent_residues,
    navigation_rank,
)

LIFTED_HEIGHTS = (1, 2, 5, 7)


def selectable_residues() -> tuple[int, ...]:
    """Return every Singer column, including the target-critical zero column."""

    return tuple(incumbent_residues())


def column_lift_basis(lifted_residues: Iterable[int]) -> list[int]:
    lifted = set(int(value) for value in lifted_residues)
    residues = incumbent_residues()
    values = [
        height * MODULUS + residue
        for residue in residues
        for height in (LIFTED_HEIGHTS if residue in lifted else HEIGHTS)
    ]
    minimum = min(values)
    return sorted(value - minimum for value in values)


def iter_lift_subsets(
    *,
    first_index_start: int,
    first_index_end: int,
    maximum_size: int,
) -> Iterable[tuple[int, ...]]:
    residues = selectable_residues()
    for first_index in range(first_index_start, first_index_end):
        suffix = residues[first_index + 1 :]
        for size in range(1, maximum_size + 1):
            for tail in itertools.combinations(suffix, size - 1):
                yield (residues[first_index], *tail)


def _prefix_rank(profile: Any) -> tuple[int, int, int, int]:
    return (
        -int(profile.covered_through),
        int(profile.missing_count),
        int(profile.weighted_missing),
        int(profile.unique_witnesses),
    )


def _row(subset: tuple[int, ...], basis: list[int], profile: Any) -> dict[str, Any]:
    return {
        "lifted_residues": list(subset),
        "basis": basis,
        "basis_sha256": basis_sha256(basis),
        "profile": asdict(profile),
    }


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation_hashes() -> dict[str, str]:
    paths = (
        Path(__file__).resolve(),
        ROOT / "scripts/diagnostics/search_heterogeneous_difference_bases.py",
        ROOT / "cognition/math_discovery/program_frontier.py",
    )
    return {str(path.relative_to(ROOT)): _hash(path) for path in paths}


def _write(output: Path, report: dict[str, Any]) -> None:
    report["implementation"] = implementation_hashes()
    atomic_write(
        output,
        json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
    )


def search(args: argparse.Namespace) -> dict[str, Any]:
    output = Path(args.output).resolve()
    if output.exists():
        report = json.loads(output.read_text(encoding="utf-8"))
        expected = (
            args.first_index_start,
            args.first_index_end,
            args.maximum_size,
            args.window,
        )
        observed = (
            int(report["first_index_start"]),
            int(report["first_index_end"]),
            int(report["maximum_size"]),
            int(report["window"]),
        )
        if observed != expected:
            raise ValueError("resume partition mismatch")
        next_first = int(report["next_first_index"])
        evaluations = int(report["evaluations"])
        best_prefix = report.get("best_prefix")
        best_navigation = report.get("best_navigation")
        discoveries = list(report.get("discoveries", []))
    else:
        next_first = args.first_index_start
        evaluations = 0
        best_prefix = None
        best_navigation = None
        discoveries: list[dict[str, Any]] = []
        report = {
            "schema_version": "1.0",
            "family": (
                "select up to four q=89 Singer residue columns and replace "
                "heights {0,1,4,6} with the vertical translate {1,2,5,7}"
            ),
            "truth_scope": (
                "exhaustive and exact for this recorded first-index partition "
                "once status is completed"
            ),
            "first_index_start": args.first_index_start,
            "first_index_end": args.first_index_end,
            "maximum_size": args.maximum_size,
            "window": args.window,
            "sources": [
                "https://arxiv.org/abs/2511.02864",
                "https://einsteinarena.com/problems/difference-bases/threads/223",
                "https://einsteinarena.com/problems/difference-bases/threads/231",
            ],
        }

    stop_requested = False

    def request_stop(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    started = time.monotonic()
    residues = selectable_residues()
    for first_index in range(next_first, args.first_index_end):
        first = residues[first_index]
        suffix = residues[first_index + 1 :]
        for size in range(1, args.maximum_size + 1):
            for tail in itertools.combinations(suffix, size - 1):
                subset = (first, *tail)
                basis = column_lift_basis(subset)
                profile = coverage_profile(basis, args.window)
                evaluations += 1
                row = None
                if (
                    best_prefix is None
                    or _prefix_rank(profile)
                    < _prefix_rank_obj(best_prefix["profile"])
                ):
                    row = _row(subset, basis, profile)
                    best_prefix = row
                if (
                    best_navigation is None
                    or navigation_rank(profile)
                    < _navigation_rank_obj(best_navigation["profile"])
                ):
                    if row is None:
                        row = _row(subset, basis, profile)
                    best_navigation = row
                if profile.covered_through >= TARGET_COVERAGE:
                    audited = exact_candidate_record(
                        basis,
                        "singer_column_lift:" + ",".join(map(str, subset)),
                    )
                    if audited["strict_improvement"]:
                        discoveries.append(
                            {"lifted_residues": list(subset), "candidate": audited}
                        )
                        report["status"] = "strict_improvement_found"
                        report["next_first_index"] = first_index
                        report["evaluations"] = evaluations
                        report["best_prefix"] = best_prefix
                        report["best_navigation"] = best_navigation
                        report["discoveries"] = discoveries
                        report["elapsed_seconds_this_process"] = round(
                            time.monotonic() - started, 6
                        )
                        _write(output, report)
                        return report
                if stop_requested:
                    break
            if stop_requested:
                break

        report["status"] = "interrupted" if stop_requested else "running"
        report["next_first_index"] = first_index + (0 if stop_requested else 1)
        report["evaluations"] = evaluations
        report["best_prefix"] = best_prefix
        report["best_navigation"] = best_navigation
        report["discoveries"] = discoveries
        report["elapsed_seconds_this_process"] = round(
            time.monotonic() - started, 6
        )
        _write(output, report)
        print(
            json.dumps(
                {
                    "completed_first_index": first_index,
                    "evaluations": evaluations,
                    "partition": [args.first_index_start, args.first_index_end],
                    "best_prefix": best_prefix["profile"] if best_prefix else None,
                },
                sort_keys=True,
            ),
            flush=True,
        )
        if stop_requested:
            return report

    report["status"] = "completed"
    report["next_first_index"] = args.first_index_end
    report["evaluations"] = evaluations
    report["best_prefix"] = best_prefix
    report["best_navigation"] = best_navigation
    report["discoveries"] = discoveries
    report["strict_improvement_found"] = bool(discoveries)
    report["elapsed_seconds_this_process"] = round(time.monotonic() - started, 6)
    _write(output, report)
    return report


def _prefix_rank_obj(profile: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        -int(profile["covered_through"]),
        int(profile["missing_count"]),
        int(profile["weighted_missing"]),
        int(profile["unique_witnesses"]),
    )


def _navigation_rank_obj(profile: dict[str, Any]) -> tuple[int, int, int, int]:
    return (
        int(profile["missing_count"]),
        int(profile["weighted_missing"]),
        -int(profile["covered_through"]),
        int(profile["unique_witnesses"]),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-index-start", type=int, required=True)
    parser.add_argument("--first-index-end", type=int, required=True)
    parser.add_argument("--maximum-size", type=int, default=4)
    parser.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    count = len(selectable_residues())
    if not 0 <= args.first_index_start < args.first_index_end <= count:
        parser.error(f"partition must satisfy 0 <= start < end <= {count}")
    if not 1 <= args.maximum_size <= count:
        parser.error("maximum size is outside the selectable residue count")
    if args.window < TARGET_COVERAGE:
        parser.error("window must include the strict-improvement target")
    report = search(args)
    print(
        json.dumps(
            {
                "status": report["status"],
                "evaluations": report["evaluations"],
                "strict_improvement_found": bool(report.get("discoveries")),
            },
            sort_keys=True,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
