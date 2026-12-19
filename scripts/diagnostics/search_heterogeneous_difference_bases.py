#!/usr/bin/env python3
"""Search beyond the affine Singer orbit with exact integer evaluation.

The three lanes deliberately explore different supersets of the published
q=89 construction:

* ``mixed_shift`` gives each lifted shell its own cyclic translation;
* ``heterogeneous_lns`` replaces residues inside individual shells;
* ``non_affine_lns`` performs unrestricted large-neighbourhood repairs.

Every accepted score is recomputed from the explicit 360-element basis.  The
search objective used between feasible solutions is only a navigation signal;
it is never treated as mathematical evidence.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import random
import signal
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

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


Q = 89
MODULUS = Q * Q + Q + 1
HEIGHTS = (0, 1, 4, 6)
BASIS_SIZE = 360
INCUMBENT_COVERAGE = 49_109
TARGET_COVERAGE = 49_110
INCUMBENT_RATIO = BASIS_SIZE * BASIS_SIZE / INCUMBENT_COVERAGE
DEFAULT_WINDOW = 49_250
LANES = ("mixed_shift", "heterogeneous_lns", "non_affine_lns")


@dataclass(frozen=True)
class CoverageProfile:
    covered_through: int
    first_missing: int
    missing_count: int
    weighted_missing: int
    unique_witnesses: int
    ratio: float

    @property
    def target_covered(self) -> bool:
        return self.covered_through >= TARGET_COVERAGE


@functools.cache
def _incumbent_residue_tuple() -> tuple[int, ...]:
    seed = singer_residue_set(
        Q,
        linear_coefficient=1,
        constant_coefficient=4,
    )
    return tuple(
        affine_residues(
            seed,
            modulus=MODULUS,
            multiplier=568,
            shift=4253,
        )
    )


def incumbent_residues() -> list[int]:
    return list(_incumbent_residue_tuple())


def incumbent_basis() -> list[int]:
    return layered_difference_basis(
        incumbent_residues(),
        modulus=MODULUS,
        heights=HEIGHTS,
    )


def mixed_shell_basis(shifts: Iterable[int]) -> list[int]:
    residues = np.asarray(incumbent_residues(), dtype=np.int64)
    shift_values = tuple(int(value) % MODULUS for value in shifts)
    if len(shift_values) != len(HEIGHTS):
        raise ValueError("one cyclic shift is required per shell")
    values = np.concatenate(
        [
            height * MODULUS + ((residues + shift) % MODULUS)
            for height, shift in zip(HEIGHTS, shift_values, strict=True)
        ]
    )
    return np.sort(values).astype(int).tolist()


@functools.cache
def _upper_triangle_indices(size: int) -> tuple[np.ndarray, np.ndarray]:
    return np.triu_indices(size, 1)


def difference_counts(values: Iterable[int], window: int) -> np.ndarray:
    basis = np.asarray(sorted(set(int(value) for value in values)), dtype=np.int64)
    if basis.size < 2:
        return np.zeros(window + 1, dtype=np.int32)
    upper = _upper_triangle_indices(int(basis.size))
    differences = basis[upper[1]] - basis[upper[0]]
    differences = differences[differences <= window]
    return np.bincount(differences, minlength=window + 1)[: window + 1]


def coverage_profile(values: Iterable[int], window: int) -> CoverageProfile:
    basis = sorted(set(int(value) for value in values))
    counts = difference_counts(basis, window)
    missing = np.flatnonzero(counts[1:] == 0) + 1
    if missing.size:
        first_missing = int(missing[0])
        covered = first_missing - 1
    else:
        first_missing = window + 1
        covered = window
    # Earlier holes carry more navigation cost, but feasibility is always
    # decided solely by ``covered_through`` and the exact final auditor.
    weights = window + 1 - missing
    weighted = int(np.dot(weights, weights)) if missing.size else 0
    return CoverageProfile(
        covered_through=covered,
        first_missing=first_missing,
        missing_count=int(missing.size),
        weighted_missing=weighted,
        unique_witnesses=int(np.count_nonzero(counts[1:] == 1)),
        ratio=(len(basis) ** 2 / covered) if covered else math.inf,
    )


def navigation_rank(profile: CoverageProfile) -> tuple[int, int, int, int]:
    """Lower is better; this rank never substitutes for exact feasibility."""

    return (
        profile.missing_count,
        profile.weighted_missing,
        -profile.covered_through,
        profile.unique_witnesses,
    )


def missing_values(values: Iterable[int], window: int) -> np.ndarray:
    counts = difference_counts(values, window)
    return np.flatnonzero(counts[1:] == 0) + 1


def target_additions(
    basis: Iterable[int],
    gaps: Iterable[int],
    *,
    maximum: int,
) -> list[int]:
    existing = set(int(value) for value in basis)
    additions: set[int] = set()
    for gap in gaps:
        gap = int(gap)
        for anchor in existing:
            for value in (anchor - gap, anchor + gap):
                if 0 <= value <= maximum and value not in existing:
                    additions.add(value)
    return sorted(additions)


def shell_index(value: int) -> int | None:
    for index, height in enumerate(HEIGHTS):
        start = height * MODULUS
        if start <= value < start + MODULUS:
            return index
    return None


def mark_unique_loads(basis: list[int], window: int) -> dict[int, int]:
    counts = difference_counts(basis, window)
    array = np.asarray(basis, dtype=np.int64)
    result: dict[int, int] = {}
    for mark in basis:
        differences = np.abs(array - mark)
        differences = differences[(differences > 0) & (differences <= window)]
        result[mark] = int(np.count_nonzero(counts[differences] == 1))
    return result


def basis_sha256(basis: Iterable[int]) -> str:
    normalized = sorted(set(int(value) for value in basis))
    return hashlib.sha256(
        json.dumps(normalized, separators=(",", ":")).encode()
    ).hexdigest()


def exact_candidate_record(basis: list[int], origin: str) -> dict[str, Any]:
    normalized = sorted(set(basis))
    profile = coverage_profile(normalized, DEFAULT_WINDOW)
    audit = exact_difference_basis_metrics(normalized, max_size=2_000)
    return {
        "origin": origin,
        "basis": normalized,
        "basis_sha256": basis_sha256(normalized),
        "profile": asdict(profile),
        "exact_audit": {
            key: audit.get(key)
            for key in (
                "valid",
                "size",
                "covered_through",
                "first_missing",
                "ratio",
            )
        },
        "strict_improvement": bool(
            audit.get("valid")
            and audit.get("size") == BASIS_SIZE
            and int(audit.get("covered_through", 0)) >= TARGET_COVERAGE
            and float(audit.get("ratio", math.inf)) < INCUMBENT_RATIO
        ),
    }


def implementation_hashes() -> dict[str, str]:
    paths = (
        Path(__file__).resolve(),
        ROOT / "cognition/math_discovery/program_frontier.py",
    )
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }


class Checkpoint:
    def __init__(self, path: Path, lane: str, seed: int, window: int):
        self.path = path
        self.lane = lane
        self.seed = seed
        self.window = window

    def load(self) -> dict[str, Any] | None:
        if not self.path.exists():
            return None
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("lane") != self.lane or int(payload.get("seed")) != self.seed:
            raise ValueError("checkpoint lane/seed mismatch")
        return payload

    def write(self, payload: dict[str, Any]) -> None:
        payload["updated_at_unix"] = time.time()
        payload["implementation"] = implementation_hashes()
        atomic_write(
            self.path,
            json.dumps(payload, indent=2, sort_keys=True).encode() + b"\n",
        )


def _sample(sequence: list[int], count: int, rng: random.Random) -> list[int]:
    if len(sequence) <= count:
        return sequence
    return rng.sample(sequence, count)


def _selected_gaps(basis: list[int], window: int, rng: random.Random) -> list[int]:
    gaps = missing_values(basis, window).astype(int).tolist()
    if not gaps:
        return []
    selected = gaps[:4] + gaps[-2:]
    if len(gaps) > 6:
        selected.extend(rng.sample(gaps, min(6, len(gaps))))
    selected.append(TARGET_COVERAGE)
    return sorted(set(selected))


def _best_repair_move(
    basis: list[int],
    *,
    lane: str,
    window: int,
    rng: random.Random,
    additions_per_step: int,
    removals_per_addition: int,
    protected: set[int] | None = None,
) -> tuple[list[int], CoverageProfile, int] | None:
    gaps = _selected_gaps(basis, window, rng)
    if not gaps:
        return None
    maximum = (
        max(HEIGHTS) * MODULUS + MODULUS - 1
        if lane == "heterogeneous_lns"
        else max(basis) + MODULUS
    )
    additions = target_additions(basis, gaps, maximum=maximum)
    additions = _sample(additions, additions_per_step, rng)
    loads = mark_unique_loads(basis, window)
    best: tuple[tuple[int, int, int, int], list[int], CoverageProfile] | None = None
    evaluations = 0
    for addition in additions:
        if lane == "heterogeneous_lns":
            target_shell = shell_index(addition)
            if target_shell is None:
                continue
            eligible = [mark for mark in basis if shell_index(mark) == target_shell]
        else:
            eligible = list(basis)
        # Keep a canonical translation gauge and the Arena's required anchor.
        # Removing zero can look cheap to a local witness score while shifting
        # the entire first proof window out of reach.
        protected = protected or set()
        eligible = [mark for mark in eligible if mark != 0 and mark not in protected]
        eligible.sort(key=lambda mark: (loads[mark], rng.random()))
        # Include low-critical marks plus a random tail; the latter prevents the
        # unique-witness heuristic from becoming a hard and unjustified filter.
        chosen = eligible[:removals_per_addition]
        remaining = [mark for mark in eligible if mark not in set(chosen)]
        chosen.extend(_sample(remaining, max(2, removals_per_addition // 3), rng))
        for removal in chosen:
            candidate = [value for value in basis if value != removal]
            candidate.append(addition)
            if len(set(candidate)) != BASIS_SIZE:
                continue
            profile = coverage_profile(candidate, window)
            evaluations += 1
            item = (navigation_rank(profile), sorted(candidate), profile)
            if best is None or item[0] < best[0]:
                best = item
    if best is None:
        return None
    return best[1], best[2], evaluations


def run_lns(
    *,
    lane: str,
    iterations: int,
    seed: int,
    window: int,
    checkpoint: Checkpoint,
    checkpoint_every: int,
) -> dict[str, Any]:
    rng = random.Random(seed)
    baseline = incumbent_basis()
    baseline_profile = coverage_profile(baseline, window)
    saved = checkpoint.load()
    if saved:
        completed = int(saved["iterations_completed"])
        evaluations = int(saved["evaluations"])
        best_basis = list(saved["best_exploratory"]["basis"])
        best_profile = coverage_profile(best_basis, window)
        current = list(saved["current"]["basis"])
        current_profile = coverage_profile(current, window)
        departure_row = saved.get("best_departure", saved["current"])
        best_departure_basis = list(departure_row["basis"])
        best_departure_profile = coverage_profile(best_departure_basis, window)
        rng.setstate(_decode_random_state(saved["random_state"]))
        restarts = int(saved.get("restarts", 0))
    else:
        completed = 0
        evaluations = 0
        best_basis = baseline
        best_profile = baseline_profile
        current = baseline
        current_profile = baseline_profile
        best_departure_basis: list[int] | None = None
        best_departure_profile: CoverageProfile | None = None
        restarts = 0

    stop_requested = False

    def request_stop(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    stagnant = 0
    for iteration in range(completed + 1, iterations + 1):
        # The incumbent has one missing target and is a strict local optimum.
        # Periodic forced departures create a large-neighbourhood trajectory
        # that can subsequently repair the collateral witness losses.
        if current == baseline or stagnant >= 24:
            current = baseline
            forced = _best_repair_move(
                current,
                lane=lane,
                window=window,
                rng=rng,
                additions_per_step=160,
                removals_per_addition=32,
            )
            if forced is not None:
                current, current_profile, used = forced
                evaluations += used
                if (
                    best_departure_profile is None
                    or navigation_rank(current_profile)
                    < navigation_rank(best_departure_profile)
                ):
                    best_departure_basis = current
                    best_departure_profile = current_profile
            restarts += 1
            stagnant = 0

        proposal = _best_repair_move(
            current,
            lane=lane,
            window=window,
            rng=rng,
            additions_per_step=72,
            removals_per_addition=18,
            protected=(set(current) - set(baseline))
            if len(set(current) - set(baseline)) < 12
            else None,
        )
        if proposal is None:
            stagnant += 1
        else:
            candidate, profile, used = proposal
            evaluations += used
            edit_distance = len(set(candidate) - set(baseline))
            if edit_distance <= 12:
                # Deliberately traverse the coordinated neighbourhood instead
                # of snapping every one-swap departure back to the incumbent.
                current, current_profile = candidate, profile
                stagnant = 0
            elif navigation_rank(profile) < navigation_rank(current_profile):
                current, current_profile = candidate, profile
                stagnant = 0
            elif rng.random() < 0.08:
                current, current_profile = candidate, profile
                stagnant += 1
            else:
                stagnant += 1

            if navigation_rank(profile) < navigation_rank(best_profile):
                best_basis, best_profile = candidate, profile
            if (
                candidate != baseline
                and (
                    best_departure_profile is None
                    or navigation_rank(profile)
                    < navigation_rank(best_departure_profile)
                )
            ):
                best_departure_basis = candidate
                best_departure_profile = profile

            if profile.target_covered:
                record = exact_candidate_record(candidate, f"{lane}:iteration:{iteration}")
                if record["strict_improvement"]:
                    payload = _lns_payload(
                        lane,
                        seed,
                        window,
                        iteration,
                        evaluations,
                        restarts,
                        baseline,
                        best_basis,
                        best_departure_basis,
                        candidate,
                        rng,
                    )
                    payload["discovery"] = record
                    payload["status"] = "strict_improvement_found"
                    checkpoint.write(payload)
                    return payload

        if iteration % checkpoint_every == 0 or stop_requested:
            payload = _lns_payload(
                lane,
                seed,
                window,
                iteration,
                evaluations,
                restarts,
                baseline,
                best_basis,
                best_departure_basis,
                current,
                rng,
            )
            payload["status"] = "interrupted" if stop_requested else "running"
            checkpoint.write(payload)
            print(
                json.dumps(
                    {
                        "lane": lane,
                        "iteration": iteration,
                        "evaluations": evaluations,
                        "current": asdict(current_profile),
                        "best": asdict(best_profile),
                    },
                    sort_keys=True,
                ),
                flush=True,
            )
        if stop_requested:
            return payload

    payload = _lns_payload(
        lane,
        seed,
        window,
        iterations,
        evaluations,
        restarts,
        baseline,
        best_basis,
        best_departure_basis,
        current,
        rng,
    )
    payload["status"] = "completed_without_improvement"
    checkpoint.write(payload)
    return payload


def _lns_payload(
    lane: str,
    seed: int,
    window: int,
    iteration: int,
    evaluations: int,
    restarts: int,
    baseline: list[int],
    best_basis: list[int],
    best_departure_basis: list[int] | None,
    current: list[int],
    rng: random.Random,
) -> dict[str, Any]:
    payload = {
        "schema_version": "1.0",
        "lane": lane,
        "seed": seed,
        "window": window,
        "iterations_completed": iteration,
        "evaluations": evaluations,
        "restarts": restarts,
        "truth_scope": (
            "exact for every explicitly evaluated basis; navigation rank is "
            "heuristic and does not prove optimality of the searched family"
        ),
        "sources": [
            "https://arxiv.org/abs/2511.02864",
            "https://github.com/google-deepmind/alphaevolve_repository_of_problems",
            "https://einsteinarena.com/problems/difference-bases/threads/147",
            "https://einsteinarena.com/problems/difference-bases/threads/223",
        ],
        "incumbent": exact_candidate_record(baseline, "public_q89_singer"),
        "best_exploratory": exact_candidate_record(best_basis, f"{lane}:best"),
        "current": exact_candidate_record(current, f"{lane}:current"),
        "random_state": _encode_random_state(rng.getstate()),
    }
    if best_departure_basis is not None:
        payload["best_departure"] = exact_candidate_record(
            best_departure_basis,
            f"{lane}:best_departure",
        )
    return payload


def _encode_random_state(state: tuple[Any, ...]) -> list[Any]:
    version, inner, gaussian = state
    return [version, list(inner), gaussian]


def _decode_random_state(state: list[Any]) -> tuple[Any, ...]:
    return int(state[0]), tuple(int(value) for value in state[1]), state[2]


def run_mixed_shift(
    *,
    iterations: int,
    seed: int,
    window: int,
    checkpoint: Checkpoint,
    checkpoint_every: int,
) -> dict[str, Any]:
    rng = random.Random(seed)
    baseline = incumbent_basis()
    baseline_profile = coverage_profile(baseline, window)
    saved = checkpoint.load()
    if saved:
        completed = int(saved["iterations_completed"])
        evaluations = int(saved["evaluations"])
        archive = [
            (tuple(item["shifts"]), coverage_profile(item["basis"], window))
            for item in saved["archive"]
        ]
        rng.setstate(_decode_random_state(saved["random_state"]))
    else:
        completed = 0
        evaluations = 0
        archive = [((0, 0, 0, 0), baseline_profile)]

    for iteration in range(completed + 1, iterations + 1):
        if rng.random() < 0.35:
            shifts = tuple(rng.randrange(MODULUS) for _ in HEIGHTS)
        else:
            parent, _profile = rng.choice(archive)
            shifts_list = list(parent)
            operation = rng.choice(("subset", "independent", "reflect", "global"))
            if operation == "subset":
                delta = rng.randrange(MODULUS)
                for index in rng.sample(range(4), rng.randint(1, 3)):
                    shifts_list[index] = (shifts_list[index] + delta) % MODULUS
            elif operation == "independent":
                for index in rng.sample(range(4), rng.randint(1, 3)):
                    shifts_list[index] = (
                        shifts_list[index] + rng.randint(-512, 512)
                    ) % MODULUS
            elif operation == "reflect":
                shifts_list = [(-value) % MODULUS for value in shifts_list]
            else:
                delta = rng.randrange(MODULUS)
                shifts_list = [(value + delta) % MODULUS for value in shifts_list]
            shifts = tuple(shifts_list)

        basis = mixed_shell_basis(shifts)
        profile = coverage_profile(basis, window)
        evaluations += 1
        archive.append((shifts, profile))
        unique: dict[tuple[int, ...], CoverageProfile] = {}
        for genome, item_profile in archive:
            current = unique.get(genome)
            if current is None or navigation_rank(item_profile) < navigation_rank(current):
                unique[genome] = item_profile
        archive = sorted(unique.items(), key=lambda item: navigation_rank(item[1]))[:128]

        if profile.target_covered:
            record = exact_candidate_record(basis, f"mixed_shift:iteration:{iteration}")
            if record["strict_improvement"]:
                payload = _mixed_payload(
                    seed, window, iteration, evaluations, archive, rng
                )
                payload["discovery"] = record
                payload["status"] = "strict_improvement_found"
                checkpoint.write(payload)
                return payload

        if iteration % checkpoint_every == 0:
            payload = _mixed_payload(seed, window, iteration, evaluations, archive, rng)
            payload["status"] = "running"
            checkpoint.write(payload)
            print(
                json.dumps(
                    {
                        "lane": "mixed_shift",
                        "iteration": iteration,
                        "evaluations": evaluations,
                        "best": asdict(archive[0][1]),
                        "best_shifts": archive[0][0],
                    },
                    sort_keys=True,
                ),
                flush=True,
            )

    payload = _mixed_payload(seed, window, iterations, evaluations, archive, rng)
    payload["status"] = "completed_without_improvement"
    checkpoint.write(payload)
    return payload


def _mixed_payload(
    seed: int,
    window: int,
    iteration: int,
    evaluations: int,
    archive: list[tuple[tuple[int, ...], CoverageProfile]],
    rng: random.Random,
) -> dict[str, Any]:
    rows = []
    for shifts, profile in archive:
        basis = mixed_shell_basis(shifts)
        rows.append(
            {
                "shifts": list(shifts),
                "basis": basis,
                "basis_sha256": basis_sha256(basis),
                "profile": asdict(profile),
            }
        )
    return {
        "schema_version": "1.0",
        "lane": "mixed_shift",
        "seed": seed,
        "window": window,
        "iterations_completed": iteration,
        "evaluations": evaluations,
        "truth_scope": (
            "exact for every sampled mixed-shell shift vector; stochastic search "
            "does not exhaust all 8011^4 vectors"
        ),
        "sources": [
            "https://arxiv.org/abs/2511.02864",
            "https://github.com/google-deepmind/alphaevolve_repository_of_problems",
            "https://einsteinarena.com/problems/difference-bases/threads/223",
        ],
        "incumbent": exact_candidate_record(incumbent_basis(), "public_q89_singer"),
        "archive": rows,
        "random_state": _encode_random_state(rng.getstate()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", choices=LANES, required=True)
    parser.add_argument("--iterations", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=20260813)
    parser.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    parser.add_argument("--checkpoint-every", type=int, default=10)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.iterations < 1 or args.window < TARGET_COVERAGE:
        parser.error("iterations must be positive and window must cover the target")
    checkpoint = Checkpoint(Path(args.output).resolve(), args.lane, args.seed, args.window)
    if args.lane == "mixed_shift":
        payload = run_mixed_shift(
            iterations=args.iterations,
            seed=args.seed,
            window=args.window,
            checkpoint=checkpoint,
            checkpoint_every=args.checkpoint_every,
        )
    else:
        payload = run_lns(
            lane=args.lane,
            iterations=args.iterations,
            seed=args.seed,
            window=args.window,
            checkpoint=checkpoint,
            checkpoint_every=args.checkpoint_every,
        )
    print(
        json.dumps(
            {
                "lane": args.lane,
                "status": payload["status"],
                "iterations_completed": payload["iterations_completed"],
                "evaluations": payload["evaluations"],
            },
            sort_keys=True,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
