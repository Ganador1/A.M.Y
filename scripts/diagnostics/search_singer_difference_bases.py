#!/usr/bin/env python3
"""Exhaustively search affine Singer representatives for difference bases."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from math import gcd
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognition.math_discovery import (  # noqa: E402
    affine_residues,
    exact_difference_basis_metrics,
    layered_difference_basis,
    singer_residue_set,
)
from cognition.math_discovery.storage import atomic_write  # noqa: E402


DEFAULT_INCUMBENT = 129600 / 49109


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation_hashes() -> dict[str, str]:
    return {
        str(Path(__file__).resolve().relative_to(ROOT)): _sha256(
            Path(__file__).resolve()
        ),
        "cognition/math_discovery/program_frontier.py": _sha256(
            ROOT / "cognition/math_discovery/program_frontier.py"
        ),
    }


def is_perfect_cyclic_difference_set(
    residues: list[int], modulus: int, expected_size: int
) -> bool:
    if len(residues) != expected_size:
        return False
    seen = bytearray(modulus)
    for left in residues:
        for right in residues:
            if left == right:
                continue
            difference = (left - right) % modulus
            if seen[difference]:
                return False
            seen[difference] = 1
    return all(seen[1:])


def find_singer_recipe(q: int) -> tuple[int, int, list[int]]:
    modulus = q * q + q + 1
    for linear in range(q):
        for constant in range(1, q):
            residues = singer_residue_set(
                q,
                linear_coefficient=linear,
                constant_coefficient=constant,
            )
            if is_perfect_cyclic_difference_set(residues, modulus, q + 1):
                return linear, constant, residues
    raise RuntimeError(f"no Singer recipe found for q={q}")


def consecutive_prefix_and_shift(
    residues: list[int], modulus: int
) -> tuple[int, int]:
    """Maximize the integer prefix over all cyclic shifts with one bitset."""

    pair: list[tuple[int, int] | None] = [None] * modulus
    for left in residues:
        for right in residues:
            if left != right:
                pair[(left - right) % modulus] = (left, right)
    if any(pair[difference] is None for difference in range(1, modulus)):
        raise ValueError("residues are not a perfect cyclic difference set")

    full = (1 << modulus) - 1
    allowed = full
    for difference in range(1, modulus):
        item = pair[difference]
        assert item is not None
        _left, right = item
        start = (modulus - difference - right) % modulus
        if start + difference <= modulus:
            forbidden = ((1 << difference) - 1) << start
        else:
            first = modulus - start
            forbidden = (((1 << first) - 1) << start) | (
                (1 << (difference - first)) - 1
            )
        previous = allowed
        allowed &= full ^ forbidden
        if not allowed:
            shift = (previous & -previous).bit_length() - 1
            return difference - 1, shift
    shift = (allowed & -allowed).bit_length() - 1
    return modulus - 1, shift


def search_q(q: int, incumbent: float) -> dict[str, Any]:
    started = time.monotonic()
    modulus = q * q + q + 1
    linear, constant, seed = find_singer_recipe(q)
    best = (-1, -1, -1)
    tested = 0
    for multiplier in range(1, modulus):
        if gcd(multiplier, modulus) != 1:
            continue
        residues = sorted({multiplier * value % modulus for value in seed})
        prefix, shift = consecutive_prefix_and_shift(residues, modulus)
        tested += 1
        if prefix > best[0]:
            best = (prefix, multiplier, shift)

    prefix, multiplier, shift = best
    residues = affine_residues(
        seed,
        modulus=modulus,
        multiplier=multiplier,
        shift=shift,
    )
    basis = layered_difference_basis(
        residues,
        modulus=modulus,
        heights=(0, 1, 4, 6),
    )
    basis_size = 4 * (q + 1)
    audit = exact_difference_basis_metrics(basis, max_size=basis_size)
    needed = math.floor(basis_size * basis_size / incumbent) + 1 - 6 * modulus
    return {
        "q": q,
        "modulus": modulus,
        "polynomial": {"linear": linear, "constant": constant},
        "unit_multipliers_tested": tested,
        "affine_representatives_covered": tested * modulus,
        "needed_residual_to_beat_incumbent": needed,
        "best_residual": prefix,
        "multiplier": multiplier,
        "shift": shift,
        "basis_size": audit["size"],
        "covered_through": audit["covered_through"],
        "first_missing": audit["first_missing"],
        "ratio": audit["ratio"],
        "beats_incumbent": audit["ratio"] < incumbent,
        "basis_sha256": hashlib.sha256(
            json.dumps(basis, separators=(",", ":")).encode()
        ).hexdigest(),
        "elapsed_seconds": round(time.monotonic() - started, 6),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--q", required=True, help="comma-separated prime orders")
    parser.add_argument("--incumbent", type=float, default=DEFAULT_INCUMBENT)
    parser.add_argument(
        "--output",
        default=str(ROOT / "output" / "singer-affine-difference-basis-search.json"),
    )
    args = parser.parse_args()
    orders = [int(value) for value in args.q.split(",") if value.strip()]
    output = Path(args.output).resolve()
    current_implementation = implementation_hashes()
    if output.exists():
        report = json.loads(output.read_text(encoding="utf-8"))
        previous_implementation = report.get("implementation", {})
        for row in report["results"]:
            row.setdefault(
                "implementation",
                {
                    "status": "legacy_unattributed",
                    "report_initial_hashes": previous_implementation,
                },
            )
        report["implementation"] = current_implementation
    else:
        report = {
            "schema_version": "1.0",
            "search": "exhaustive affine Singer representatives",
            "incumbent_ratio": args.incumbent,
            "truth_scope": (
                "exact for each recorded Singer affine orbit; does not exclude "
                "non-Singer, mixed-shell, or non-affine constructions"
            ),
            "implementation": current_implementation,
            "results": [],
        }
    completed = {int(row["q"]) for row in report["results"]}
    for q in orders:
        if q in completed:
            print(f"q={q} already complete", flush=True)
            continue
        row = search_q(q, args.incumbent)
        row["implementation"] = current_implementation
        report["results"].append(row)
        report["results"].sort(key=lambda item: int(item["q"]))
        report["best"] = min(report["results"], key=lambda item: item["ratio"])
        atomic_write(
            output,
            json.dumps(report, indent=2, sort_keys=True).encode() + b"\n",
        )
        print(json.dumps(row, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
