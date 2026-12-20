#!/usr/bin/env python3
"""Solve the complete q=89 binary Singer-column lift family as a MILP."""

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
    HEIGHTS,
    MODULUS,
    TARGET_COVERAGE,
    exact_candidate_record,
    incumbent_residues,
)
from scripts.diagnostics.search_singer_column_lifts import (  # noqa: E402
    column_lift_basis,
)

Condition = tuple[int, int, int, int]


def build_witness_conditions(
    target: int = TARGET_COVERAGE,
) -> tuple[set[int], dict[int, set[Condition]], tuple[int, ...]]:
    """Map each difference to the two-column state assignments witnessing it."""

    residues = tuple(incumbent_residues())
    fixed: set[int] = set()
    conditions: dict[int, set[Condition]] = defaultdict(set)
    for left_height_index in range(len(HEIGHTS)):
        for right_height_index in range(left_height_index + 1, len(HEIGHTS)):
            difference = (
                HEIGHTS[right_height_index] - HEIGHTS[left_height_index]
            ) * MODULUS
            if difference <= target:
                fixed.add(difference)

    for left_index, left_residue in enumerate(residues):
        for right_index in range(left_index + 1, len(residues)):
            right_residue = residues[right_index]
            for left_state in (0, 1):
                for right_state in (0, 1):
                    condition = (
                        left_index,
                        left_state,
                        right_index,
                        right_state,
                    )
                    for left_height in HEIGHTS:
                        left_value = (
                            (left_height + left_state) * MODULUS + left_residue
                        )
                        for right_height in HEIGHTS:
                            right_value = (
                                (right_height + right_state) * MODULUS
                                + right_residue
                            )
                            difference = abs(right_value - left_value)
                            if 1 <= difference <= target:
                                conditions[difference].add(condition)
    return fixed, conditions, residues


def condition_holds(condition: Condition, states: tuple[int, ...]) -> bool:
    left, left_state, right, right_state = condition
    return states[left] == left_state and states[right] == right_state


def model_dimensions(target: int = TARGET_COVERAGE) -> dict[str, int]:
    fixed, coverage, residues = build_witness_conditions(target)
    conditions = set().union(
        *(coverage[difference] for difference in range(1, target + 1) if difference not in fixed)
    )
    return {
        "columns": len(residues),
        "condition_variables": len(conditions),
        "conditional_differences": target - len(fixed),
        "fixed_differences": len(fixed),
    }


def build_milp(target: int = TARGET_COVERAGE) -> dict[str, Any]:
    fixed, coverage, residues = build_witness_conditions(target)
    conditions = sorted(
        set().union(
            *(
                coverage[difference]
                for difference in range(1, target + 1)
                if difference not in fixed
            )
        )
    )
    condition_index = {condition: index for index, condition in enumerate(conditions)}
    column_count = len(residues)
    variable_count = column_count + len(conditions)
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

    for condition, local_index in condition_index.items():
        left, left_state, right, right_state = condition
        y = column_count + local_index
        # y <= literal(left)
        if left_state:
            add_constraint({y: 1.0, left: -1.0}, -np.inf, 0.0)
        else:
            add_constraint({y: 1.0, left: 1.0}, -np.inf, 1.0)
        # y <= literal(right)
        if right_state:
            add_constraint({y: 1.0, right: -1.0}, -np.inf, 0.0)
        else:
            add_constraint({y: 1.0, right: 1.0}, -np.inf, 1.0)
        # y >= literal(left) + literal(right) - 1
        left_coefficient = 2 * left_state - 1
        right_coefficient = 2 * right_state - 1
        constant = (1 - left_state) + (1 - right_state) - 1
        add_constraint(
            {
                y: 1.0,
                left: -float(left_coefficient),
                right: -float(right_coefficient),
            },
            float(constant),
            np.inf,
        )

    for difference in range(1, target + 1):
        if difference in fixed:
            continue
        witnesses = coverage[difference]
        if not witnesses:
            raise ValueError(f"difference {difference} has no possible witness")
        add_constraint(
            {
                column_count + condition_index[condition]: 1.0
                for condition in witnesses
            },
            1.0,
            np.inf,
        )

    matrix = coo_matrix(
        (data, (row_indices, column_indices)),
        shape=(len(lower), variable_count),
    ).tocsr()
    objective = np.zeros(variable_count, dtype=float)
    objective[:column_count] = 1.0
    integrality = np.zeros(variable_count, dtype=np.uint8)
    integrality[:column_count] = 1
    return {
        "objective": objective,
        "integrality": integrality,
        "bounds": Bounds(np.zeros(variable_count), np.ones(variable_count)),
        "constraints": LinearConstraint(
            matrix,
            np.asarray(lower, dtype=float),
            np.asarray(upper, dtype=float),
        ),
        "residues": residues,
        "conditions": conditions,
        "matrix_shape": matrix.shape,
        "matrix_nonzeros": int(matrix.nnz),
        "fixed_differences": len(fixed),
        "granularity": "column",
    }


def incumbent_mark_labels() -> tuple[tuple[int, int], ...]:
    return tuple(
        (residue, height)
        for residue in incumbent_residues()
        for height in HEIGHTS
    )


def independent_mark_lift_basis(selected_indices: list[int]) -> list[int]:
    selected = set(int(index) for index in selected_indices)
    labels = incumbent_mark_labels()
    values = [
        (height + int(index in selected)) * MODULUS + residue
        for index, (residue, height) in enumerate(labels)
    ]
    if len(set(values)) != len(values):
        raise ValueError("selected independent mark lifts create a collision")
    minimum = min(values)
    return sorted(value - minimum for value in values)


def build_mark_lift_milp(target: int = TARGET_COVERAGE) -> dict[str, Any]:
    labels = incumbent_mark_labels()
    condition_coverage: dict[int, set[Condition]] = defaultdict(set)
    conditions: list[Condition] = []
    for left_index, (left_residue, left_height) in enumerate(labels):
        left_base = left_height * MODULUS + left_residue
        for right_index in range(left_index + 1, len(labels)):
            right_residue, right_height = labels[right_index]
            right_base = right_height * MODULUS + right_residue
            for left_state in (0, 1):
                for right_state in (0, 1):
                    condition = (
                        left_index,
                        left_state,
                        right_index,
                        right_state,
                    )
                    conditions.append(condition)
                    difference = abs(
                        right_base
                        + right_state * MODULUS
                        - left_base
                        - left_state * MODULUS
                    )
                    if 1 <= difference <= target:
                        condition_coverage[difference].add(condition)

    condition_index = {condition: index for index, condition in enumerate(conditions)}
    mark_count = len(labels)
    variable_count = mark_count + len(conditions)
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

    for condition, local_index in condition_index.items():
        left, left_state, right, right_state = condition
        y = mark_count + local_index
        if left_state:
            add_constraint({y: 1.0, left: -1.0}, -np.inf, 0.0)
        else:
            add_constraint({y: 1.0, left: 1.0}, -np.inf, 1.0)
        if right_state:
            add_constraint({y: 1.0, right: -1.0}, -np.inf, 0.0)
        else:
            add_constraint({y: 1.0, right: 1.0}, -np.inf, 1.0)
        left_coefficient = 2 * left_state - 1
        right_coefficient = 2 * right_state - 1
        constant = (1 - left_state) + (1 - right_state) - 1
        add_constraint(
            {
                y: 1.0,
                left: -float(left_coefficient),
                right: -float(right_coefficient),
            },
            float(constant),
            np.inf,
        )

    for difference in range(1, target + 1):
        witnesses = condition_coverage[difference]
        if not witnesses:
            raise ValueError(f"difference {difference} has no possible witness")
        add_constraint(
            {
                mark_count + condition_index[condition]: 1.0
                for condition in witnesses
            },
            1.0,
            np.inf,
        )

    # Moving h=0 onto an unmoved h=1 mark would merge two marks.  Requiring
    # x(h=0) <= x(h=1) keeps all 360 labels distinct.  No other +m collision
    # is possible for heights {0,1,4,6}.
    for residue_offset in range(len(incumbent_residues())):
        base = residue_offset * len(HEIGHTS)
        add_constraint({base: 1.0, base + 1: -1.0}, -np.inf, 0.0)

    matrix = coo_matrix(
        (data, (row_indices, column_indices)),
        shape=(len(lower), variable_count),
    ).tocsr()
    objective = np.zeros(variable_count, dtype=float)
    objective[:mark_count] = 1.0
    integrality = np.zeros(variable_count, dtype=np.uint8)
    integrality[:mark_count] = 1
    return {
        "objective": objective,
        "integrality": integrality,
        "bounds": Bounds(np.zeros(variable_count), np.ones(variable_count)),
        "constraints": LinearConstraint(
            matrix,
            np.asarray(lower, dtype=float),
            np.asarray(upper, dtype=float),
        ),
        "labels": labels,
        "conditions": conditions,
        "matrix_shape": matrix.shape,
        "matrix_nonzeros": int(matrix.nnz),
        "fixed_differences": 0,
        "granularity": "mark",
    }


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation_hashes() -> dict[str, str]:
    paths = (
        Path(__file__).resolve(),
        ROOT / "scripts/diagnostics/search_singer_column_lifts.py",
        ROOT / "scripts/diagnostics/search_heterogeneous_difference_bases.py",
        ROOT / "cognition/math_discovery/program_frontier.py",
    )
    return {str(path.relative_to(ROOT)): _hash(path) for path in paths}


def solve(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    model = (
        build_milp(args.target)
        if args.granularity == "column"
        else build_mark_lift_milp(args.target)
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
    entities = model.get("residues", model.get("labels"))
    selected: list[int] = []
    candidate = None
    if result.x is not None:
        selected = [
            index
            for index in range(len(entities))
            if float(result.x[index]) >= 0.5
        ]
        selected_values = (
            [entities[index] for index in selected]
            if args.granularity == "column"
            else selected
        )
        candidate = exact_candidate_record(
            (
                column_lift_basis(selected_values)
                if args.granularity == "column"
                else independent_mark_lift_basis(selected)
            ),
            f"complete_binary_singer_{args.granularity}_lift_milp",
        )
    else:
        selected_values = []
    payload = {
        "schema_version": "1.0",
        "family": (
            "all binary vertical lifts of all 90 q=89 Singer columns"
            if args.granularity == "column"
            else "independent binary vertical lifts of all 360 q=89 Singer marks"
        ),
        "granularity": args.granularity,
        "truth_scope": (
            "the explicit candidate is exactly audited; solver infeasibility or "
            "optimality is a HiGHS MILP result, not a formal proof certificate"
        ),
        "target": args.target,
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
            "binary_variables": len(entities),
            "condition_variables": len(model["conditions"]),
            "fixed_differences": model["fixed_differences"],
        },
        "selected_lifted_entities": selected_values,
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
    parser.add_argument("--granularity", choices=("column", "mark"), default="column")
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
                "selected_entities": len(payload["selected_lifted_entities"]),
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
