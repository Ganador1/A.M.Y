#!/usr/bin/env python3
"""Exact MILP repair over incumbent marks plus frontier-witness additions."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognition.math_discovery.storage import atomic_write  # noqa: E402
from scripts.diagnostics.search_heterogeneous_difference_bases import (  # noqa: E402
    BASIS_SIZE,
    MODULUS,
    TARGET_COVERAGE,
    exact_candidate_record,
    incumbent_basis,
    target_additions,
)


def repair_pool(
    *,
    target: int = TARGET_COVERAGE,
    include_next: bool = True,
    maximum: int | None = None,
) -> tuple[int, ...]:
    incumbent = incumbent_basis()
    gaps = [target, target + 1] if include_next else [target]
    additions = target_additions(
        incumbent,
        gaps,
        maximum=max(incumbent) if maximum is None else int(maximum),
    )
    return tuple(sorted(set(incumbent) | set(additions)))


def build_repair_milp(
    *,
    target: int = TARGET_COVERAGE,
    include_next: bool = True,
    maximum: int | None = None,
    pool_values: tuple[int, ...] | None = None,
    allow_slack: bool = False,
    force_target: bool = False,
) -> dict[str, Any]:
    incumbent = set(incumbent_basis())
    pool = (
        tuple(sorted(set(int(value) for value in pool_values)))
        if pool_values is not None
        else repair_pool(
            target=target,
            include_next=include_next,
            maximum=maximum,
        )
    )
    pool_index = {value: index for index, value in enumerate(pool)}
    witnesses: dict[int, list[int]] = defaultdict(list)
    pairs: list[tuple[int, int]] = []
    for left_index, left in enumerate(pool):
        for right_index in range(left_index + 1, len(pool)):
            difference = pool[right_index] - left
            if difference > target:
                break
            pair_index = len(pairs)
            pairs.append((left_index, right_index))
            witnesses[difference].append(pair_index)
    empty = [difference for difference in range(1, target + 1) if not witnesses[difference]]
    if empty:
        raise ValueError(f"repair pool has no possible witness for {empty[:8]}")

    mark_count = len(pool)
    slack_count = target if allow_slack else 0
    variable_count = mark_count + len(pairs) + slack_count
    slack_offset = mark_count + len(pairs)
    row_indices: list[int] = []
    column_indices: list[int] = []
    data: list[float] = []
    lower: list[float] = []
    upper: list[float] = []

    def add_constraint(coefficients: dict[int, float], lb: float, ub: float) -> None:
        row = len(lower)
        for column, value in coefficients.items():
            row_indices.append(row)
            column_indices.append(column)
            data.append(value)
        lower.append(lb)
        upper.append(ub)

    for pair_index, (left, right) in enumerate(pairs):
        y = mark_count + pair_index
        add_constraint({y: 1.0, left: -1.0}, -np.inf, 0.0)
        add_constraint({y: 1.0, right: -1.0}, -np.inf, 0.0)
        add_constraint({y: 1.0, left: -1.0, right: -1.0}, -1.0, np.inf)

    for difference in range(1, target + 1):
        coefficients = {
            mark_count + pair_index: 1.0
            for pair_index in witnesses[difference]
        }
        if allow_slack:
            coefficients[slack_offset + difference - 1] = 1.0
        add_constraint(coefficients, 1.0, np.inf)

    add_constraint(
        {index: 1.0 for index in range(mark_count)},
        float(BASIS_SIZE),
        float(BASIS_SIZE),
    )

    matrix = coo_matrix(
        (data, (row_indices, column_indices)),
        shape=(len(lower), variable_count),
    ).tocsr()
    objective = np.zeros(variable_count, dtype=float)
    for value, index in pool_index.items():
        if value not in incumbent:
            objective[index] = 1e-4 if allow_slack else 1.0
    if allow_slack:
        # Primarily minimize the number of uncovered differences.  A bounded
        # early-gap premium breaks ties without introducing huge coefficients.
        for difference in range(1, target + 1):
            objective[slack_offset + difference - 1] = (
                1.0 + (target - difference) / target
            )
    integrality = np.zeros(variable_count, dtype=np.uint8)
    integrality[:mark_count] = 1
    lower_bounds = np.zeros(variable_count)
    upper_bounds = np.ones(variable_count)
    if allow_slack and force_target:
        upper_bounds[slack_offset + target - 1] = 0.0
    return {
        "objective": objective,
        "integrality": integrality,
        "bounds": Bounds(lower_bounds, upper_bounds),
        "constraints": LinearConstraint(
            matrix,
            np.asarray(lower, dtype=float),
            np.asarray(upper, dtype=float),
        ),
        "pool": pool,
        "pairs": pairs,
        "matrix_shape": matrix.shape,
        "matrix_nonzeros": int(matrix.nnz),
        "incumbent_pool_marks": sum(value in incumbent for value in pool),
        "addition_pool_marks": sum(value not in incumbent for value in pool),
        "allow_slack": allow_slack,
        "slack_offset": slack_offset,
        "slack_count": slack_count,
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


def solve(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    model = build_repair_milp(
        target=args.target,
        include_next=not args.target_only,
        maximum=args.maximum,
    )
    built_seconds = time.monotonic() - started
    result = milp(
        c=model["objective"],
        integrality=model["integrality"],
        bounds=model["bounds"],
        constraints=model["constraints"],
        options={
            "time_limit": float(args.time_limit),
            "mip_rel_gap": 0.0,
            "presolve": True,
            "disp": bool(args.display_solver),
        },
    )
    selected: list[int] = []
    candidate = None
    if result.x is not None:
        selected = [
            value
            for index, value in enumerate(model["pool"])
            if float(result.x[index]) >= 0.5
        ]
        candidate = exact_candidate_record(
            selected,
            "incumbent_plus_frontier_witness_pool_milp",
        )
    incumbent = set(incumbent_basis())
    payload = {
        "schema_version": "1.0",
        "family": (
            "choose exactly 360 values from the incumbent plus every in-span "
            "value that witnesses target 49110 or 49111 against an incumbent mark"
        ),
        "truth_scope": (
            "exact for the explicit finite pool; this does not cover additions "
            "outside the incumbent span or additions requiring only new anchors"
        ),
        "target": args.target,
        "include_next_target": not args.target_only,
        "pool_maximum": args.maximum,
        "solver": "scipy.optimize.milp/HiGHS",
        "solver_status": int(result.status),
        "solver_success": bool(result.success),
        "solver_message": str(result.message),
        "solver_objective": float(result.fun) if result.fun is not None else None,
        "solver_mip_gap": (
            float(result.mip_gap) if getattr(result, "mip_gap", None) is not None else None
        ),
        "solver_mip_node_count": (
            int(result.mip_node_count)
            if getattr(result, "mip_node_count", None) is not None
            else None
        ),
        "model": {
            "matrix_shape": list(model["matrix_shape"]),
            "matrix_nonzeros": model["matrix_nonzeros"],
            "pool_marks": len(model["pool"]),
            "incumbent_pool_marks": model["incumbent_pool_marks"],
            "addition_pool_marks": model["addition_pool_marks"],
            "pair_variables": len(model["pairs"]),
        },
        "selected_basis": selected,
        "added_marks": sorted(set(selected) - incumbent),
        "removed_marks": sorted(incumbent - set(selected)),
        "candidate": candidate,
        "build_seconds": round(built_seconds, 6),
        "elapsed_seconds": round(time.monotonic() - started, 6),
        "implementation": implementation_hashes(),
    }
    output = Path(args.output).resolve()
    atomic_write(
        output,
        json.dumps(payload, indent=2, sort_keys=True).encode() + b"\n",
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, default=TARGET_COVERAGE)
    parser.add_argument("--target-only", action="store_true")
    parser.add_argument(
        "--maximum",
        type=int,
        default=max(incumbent_basis()),
        help=(
            "largest allowed pool value; use "
            f"{max(incumbent_basis()) + MODULUS} for one extra q=89 shell"
        ),
    )
    parser.add_argument("--time-limit", type=float, default=1_800.0)
    parser.add_argument("--display-solver", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.target < 1 or args.time_limit <= 0:
        parser.error("target and time limit must be positive")
    payload = solve(args)
    print(
        json.dumps(
            {
                "solver_status": payload["solver_status"],
                "solver_success": payload["solver_success"],
                "selected_marks": len(payload["selected_basis"]),
                "added_marks": len(payload["added_marks"]),
                "strict_improvement": bool(
                    payload.get("candidate")
                    and payload["candidate"]["strict_improvement"]
                ),
            },
            sort_keys=True,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
