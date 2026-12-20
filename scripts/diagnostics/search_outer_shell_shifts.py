#!/usr/bin/env python3
"""Exhaust independent cyclic translations of the q=89 outer Singer shells."""

from __future__ import annotations

import argparse
import hashlib
import json
import signal
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognition.math_discovery.storage import atomic_write  # noqa: E402
from scripts.diagnostics.search_heterogeneous_difference_bases import (  # noqa: E402
    CoverageProfile,
    HEIGHTS,
    MODULUS,
    TARGET_COVERAGE,
    basis_sha256,
    coverage_profile,
    exact_candidate_record,
    incumbent_residues,
    navigation_rank,
)


def outer_shell_basis(bottom_shift: int, top_shift: int) -> list[int]:
    residues = np.asarray(incumbent_residues(), dtype=np.int64)
    shells = (
        np.sort((residues + bottom_shift) % MODULUS),
        residues + HEIGHTS[1] * MODULUS,
        residues + HEIGHTS[2] * MODULUS,
        np.sort((residues + top_shift) % MODULUS)
        + HEIGHTS[3] * MODULUS,
    )
    return np.concatenate(shells).astype(int).tolist()


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation_hashes() -> dict[str, str]:
    paths = (
        Path(__file__).resolve(),
        ROOT / "scripts/diagnostics/search_heterogeneous_difference_bases.py",
        ROOT / "cognition/math_discovery/program_frontier.py",
    )
    return {str(path.relative_to(ROOT)): _hash(path) for path in paths}


def _best_row(
    basis: list[int],
    bottom_shift: int,
    top_shift: int,
    window: int,
) -> dict[str, Any]:
    profile = coverage_profile(basis, window)
    return {
        "bottom_shift": bottom_shift,
        "top_shift": top_shift,
        "basis": basis,
        "basis_sha256": basis_sha256(basis),
        "profile": asdict(profile),
    }


def _rank(row: dict[str, Any]) -> tuple[int, int, int, int]:
    return navigation_rank(CoverageProfile(**row["profile"]))


def search(args: argparse.Namespace) -> dict[str, Any]:
    output = Path(args.output).resolve()
    if output.exists():
        report = json.loads(output.read_text(encoding="utf-8"))
        if (
            int(report["start_bottom_shift"]) != args.start_bottom_shift
            or int(report["end_bottom_shift"]) != args.end_bottom_shift
            or int(report["window"]) != args.window
        ):
            raise ValueError("resume partition mismatch")
        next_bottom = int(report["next_bottom_shift"])
        evaluations = int(report["evaluations"])
        best = report.get("best_exploratory")
        best_rank = _rank(best) if best is not None else None
        discoveries = list(report.get("discoveries", []))
    else:
        next_bottom = args.start_bottom_shift
        evaluations = 0
        best = None
        best_rank = None
        discoveries: list[dict[str, Any]] = []
        report = {
            "schema_version": "1.0",
            "family": (
                "independent cyclic shifts of h=0 and h=6 q=89 Singer shells; "
                "h=1 and h=4 fixed to the incumbent"
            ),
            "truth_scope": (
                "exhaustive and exact for the recorded bottom-shift partition "
                "once status is completed"
            ),
            "start_bottom_shift": args.start_bottom_shift,
            "end_bottom_shift": args.end_bottom_shift,
            "window": args.window,
            "sources": [
                "https://arxiv.org/abs/2511.02864",
                "https://github.com/google-deepmind/alphaevolve_repository_of_problems",
                "https://einsteinarena.com/problems/difference-bases/threads/147",
                "https://einsteinarena.com/problems/difference-bases/threads/223",
            ],
        }

    stop_requested = False

    def request_stop(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    started = time.monotonic()
    for bottom_shift in range(next_bottom, args.end_bottom_shift):
        for top_shift in range(MODULUS):
            basis = outer_shell_basis(bottom_shift, top_shift)
            profile = coverage_profile(basis, args.window)
            rank = navigation_rank(profile)
            evaluations += 1
            if best_rank is None or rank < best_rank:
                best = _best_row(
                    basis,
                    bottom_shift,
                    top_shift,
                    args.window,
                )
                best_rank = rank
            if profile.covered_through >= TARGET_COVERAGE:
                audited = exact_candidate_record(
                    basis,
                    f"outer_shell_shifts:{bottom_shift}:{top_shift}",
                )
                if audited["strict_improvement"]:
                    discoveries.append(
                        {
                            "bottom_shift": bottom_shift,
                            "top_shift": top_shift,
                            "candidate": audited,
                        }
                    )
                    report["status"] = "strict_improvement_found"
                    report["next_bottom_shift"] = bottom_shift
                    report["evaluations"] = evaluations
                    report["best_exploratory"] = best
                    report["discoveries"] = discoveries
                    report["implementation"] = implementation_hashes()
                    report["elapsed_seconds_this_process"] = round(
                        time.monotonic() - started, 6
                    )
                    atomic_write(
                        output,
                        json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
                    )
                    return report

        report["status"] = "running"
        report["next_bottom_shift"] = bottom_shift + 1
        report["evaluations"] = evaluations
        report["best_exploratory"] = best
        report["discoveries"] = discoveries
        report["implementation"] = implementation_hashes()
        report["elapsed_seconds_this_process"] = round(
            time.monotonic() - started, 6
        )
        if (
            (bottom_shift + 1 - args.start_bottom_shift) % args.checkpoint_rows == 0
            or stop_requested
        ):
            atomic_write(
                output,
                json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
            )
            print(
                json.dumps(
                    {
                        "bottom_shift_completed": bottom_shift,
                        "evaluations": evaluations,
                        "best": best["profile"] if best else None,
                        "partition": [
                            args.start_bottom_shift,
                            args.end_bottom_shift,
                        ],
                    },
                    sort_keys=True,
                ),
                flush=True,
            )
        if stop_requested:
            report["status"] = "interrupted"
            atomic_write(
                output,
                json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
            )
            return report

    report["status"] = "completed"
    report["next_bottom_shift"] = args.end_bottom_shift
    report["evaluations"] = evaluations
    report["best_exploratory"] = best
    report["discoveries"] = discoveries
    report["implementation"] = implementation_hashes()
    report["elapsed_seconds_this_process"] = round(time.monotonic() - started, 6)
    report["strict_improvement_found"] = bool(discoveries)
    atomic_write(
        output,
        json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-bottom-shift", type=int, required=True)
    parser.add_argument("--end-bottom-shift", type=int, required=True)
    parser.add_argument("--window", type=int, default=TARGET_COVERAGE)
    parser.add_argument("--checkpoint-rows", type=int, default=5)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if not 0 <= args.start_bottom_shift < args.end_bottom_shift <= MODULUS:
        parser.error("partition must satisfy 0 <= start < end <= 8011")
    if args.window < TARGET_COVERAGE:
        parser.error("window must include the strict-improvement target")
    report = search(args)
    print(
        json.dumps(
            {
                "status": report["status"],
                "partition": [args.start_bottom_shift, args.end_bottom_shift],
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
