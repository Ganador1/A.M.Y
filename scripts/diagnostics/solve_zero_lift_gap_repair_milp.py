#!/usr/bin/env python3
"""Exact MILP repair around the target-covering q=89 zero-column lift."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import milp

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cognition.math_discovery.storage import atomic_write  # noqa: E402
from scripts.diagnostics.search_heterogeneous_difference_bases import (  # noqa: E402
    HEIGHTS,
    MODULUS,
    TARGET_COVERAGE,
    difference_counts,
    exact_candidate_record,
    incumbent_basis,
    incumbent_residues,
    target_additions,
)
from scripts.diagnostics.solve_difference_basis_repair_milp import (  # noqa: E402
    build_repair_milp,
)

LIFTED_HEIGHTS = (1, 2, 5, 7)


def unnormalized_zero_column_lift() -> list[int]:
    return sorted(
        height * MODULUS + residue
        for residue in incumbent_residues()
        for height in (LIFTED_HEIGHTS if residue == 0 else HEIGHTS)
    )


def seed_gaps(target: int = TARGET_COVERAGE) -> list[int]:
    counts = difference_counts(unnormalized_zero_column_lift(), target)
    return (np.flatnonzero(counts[1:] == 0) + 1).astype(int).tolist()


def scored_seed_additions(maximum: int) -> list[tuple[int, int]]:
    seed = unnormalized_zero_column_lift()
    seed_set = set(seed)
    gaps = seed_gaps()
    additions = target_additions(seed, gaps, maximum=maximum)
    rows: list[tuple[int, int, int]] = []
    for value in additions:
        repaired = sum(
            any(abs(value - anchor) == gap for anchor in seed_set)
            for gap in gaps
        )
        rows.append((-repaired, abs(value - max(seed)), value))
    rows.sort()
    return [(value, -negative_repaired) for negative_repaired, _distance, value in rows]


def repair_pool(
    maximum: int,
    candidate_limit: int,
    *,
    single_offset: int = 0,
) -> tuple[int, ...]:
    values = set(incumbent_basis()) | set(unnormalized_zero_column_lift())
    scored = scored_seed_additions(maximum)
    multi = [value for value, score in scored if score > 1]
    singles = [value for value, score in scored if score == 1]
    remaining = max(0, candidate_limit - len(multi))
    values.update(multi)
    values.update(singles[single_offset : single_offset + remaining])
    return tuple(sorted(values))


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation_hashes() -> dict[str, str]:
    paths = (
        Path(__file__).resolve(),
        ROOT / "scripts/diagnostics/solve_difference_basis_repair_milp.py",
        ROOT / "scripts/diagnostics/search_heterogeneous_difference_bases.py",
        ROOT / "cognition/math_discovery/program_frontier.py",
    )
    return {str(path.relative_to(ROOT)): _hash(path) for path in paths}


def solve(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    seed = unnormalized_zero_column_lift()
    pool = repair_pool(
        args.maximum,
        args.candidate_limit,
        single_offset=args.single_offset,
    )
    model = build_repair_milp(
        target=args.target,
        pool_values=pool,
        allow_slack=False,
    )
    built_seconds = time.monotonic() - started
    # Rebase the objective around the target-covering seed, not the original
    # incumbent used by the generic builder.
    model["objective"][:] = 0.0
    seed_set = set(seed)
    for index, value in enumerate(model["pool"]):
        if value not in seed_set:
            model["objective"][index] = 1.0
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
        candidate = exact_candidate_record(selected, "zero_column_lift_gap_repair_milp")
    payload = {
        "schema_version": "1.0",
        "family": (
            "exact repair around the zero-column lift using incumbent marks and "
            "ranked additions for its fourteen pre-target gaps"
        ),
        "truth_scope": (
            "exact for the finite recorded pool; ranked truncation does not "
            "exhaust all 3376 seed-gap additions unless candidate_limit is 3376"
        ),
        "target": args.target,
        "maximum": args.maximum,
        "candidate_limit": args.candidate_limit,
        "single_offset": args.single_offset,
        "seed": {
            "basis": seed,
            "gaps_through_target": seed_gaps(args.target),
            "candidate": exact_candidate_record(seed, "zero_column_lift_seed"),
        },
        "solver_status": int(result.status),
        "solver_success": bool(result.success),
        "solver_message": str(result.message),
        "solver_objective": float(result.fun) if result.fun is not None else None,
        "solver_mip_gap": (
            float(result.mip_gap) if getattr(result, "mip_gap", None) is not None else None
        ),
        "model": {
            "pool_size": len(pool),
            "pair_variables": len(model["pairs"]),
            "matrix_shape": list(model["matrix_shape"]),
            "matrix_nonzeros": model["matrix_nonzeros"],
        },
        "selected_basis": selected,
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
    parser.add_argument("--maximum", type=int, default=63044)
    parser.add_argument("--candidate-limit", type=int, default=512)
    parser.add_argument("--single-offset", type=int, default=0)
    parser.add_argument("--time-limit", type=float, default=1_800.0)
    parser.add_argument("--display-solver", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if min(args.target, args.maximum, args.candidate_limit, args.time_limit) <= 0:
        parser.error("all bounds must be positive")
    if args.single_offset < 0:
        parser.error("single offset must be nonnegative")
    payload = solve(args)
    print(
        json.dumps(
            {
                "solver_status": payload["solver_status"],
                "solver_success": payload["solver_success"],
                "selected_marks": len(payload["selected_basis"]),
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
