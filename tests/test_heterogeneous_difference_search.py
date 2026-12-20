import numpy as np

from cognition.math_discovery import exact_difference_basis_metrics
from scripts.diagnostics.search_heterogeneous_difference_bases import (
    DEFAULT_WINDOW,
    INCUMBENT_COVERAGE,
    MODULUS,
    TARGET_COVERAGE,
    CoverageProfile,
    basis_sha256,
    coverage_profile,
    difference_counts,
    incumbent_basis,
    mixed_shell_basis,
    navigation_rank,
    shell_index,
    target_additions,
    _best_repair_move,
)
from scripts.diagnostics.search_outer_shell_shifts import outer_shell_basis
from scripts.diagnostics.search_singer_column_lifts import (
    column_lift_basis,
    iter_lift_subsets,
    selectable_residues,
)
from scripts.diagnostics.solve_singer_column_lift_milp import (
    build_witness_conditions,
    condition_holds,
    independent_mark_lift_basis,
    model_dimensions,
)
from scripts.diagnostics.solve_difference_basis_repair_milp import repair_pool
from scripts.diagnostics.solve_zero_lift_gap_repair_milp import (
    seed_gaps,
    unnormalized_zero_column_lift,
)


def test_numpy_profile_matches_independent_exact_incumbent_audit():
    basis = incumbent_basis()
    profile = coverage_profile(basis, DEFAULT_WINDOW)
    exact = exact_difference_basis_metrics(basis)

    assert len(basis) == 360
    assert profile.covered_through == INCUMBENT_COVERAGE
    assert profile.first_missing == INCUMBENT_COVERAGE + 1
    assert profile.covered_through == exact["covered_through"]
    assert profile.ratio == exact["ratio"]
    assert basis_sha256(basis) == (
        "498eaa873e07f473c282b00c8d7df51a706267d9438a99e1cef1c7abed1bc018"
    )


def test_difference_counts_matches_small_brute_force():
    basis = [0, 1, 4, 6]
    counts = difference_counts(basis, 8)
    brute = np.zeros(9, dtype=np.int32)
    for index, left in enumerate(basis):
        for right in basis[index + 1 :]:
            brute[right - left] += 1

    assert np.array_equal(counts, brute)


def test_target_additions_are_complete_inside_bound():
    basis = [0, 3, 7]
    additions = target_additions(basis, [4], maximum=12)

    assert additions == [4, 11]
    assert all(
        any(abs(value - anchor) == 4 for anchor in basis)
        for value in additions
    )


def test_mixed_zero_shift_is_incumbent_and_shells_are_detected():
    assert mixed_shell_basis([0, 0, 0, 0]) == incumbent_basis()
    for index, height in enumerate((0, 1, 4, 6)):
        assert shell_index(height * MODULUS) == index
        assert shell_index(height * MODULUS + MODULUS - 1) == index
    assert shell_index(2 * MODULUS) is None


def test_navigation_rank_prefers_a_strictly_covered_target():
    incumbent = coverage_profile(incumbent_basis(), TARGET_COVERAGE)
    extended = CoverageProfile(
        covered_through=TARGET_COVERAGE,
        first_missing=TARGET_COVERAGE + 1,
        missing_count=0,
        weighted_missing=0,
        unique_witnesses=100,
        ratio=2.0,
    )

    assert navigation_rank(extended) < navigation_rank(incumbent)


def test_large_neighbourhood_move_preserves_zero_anchor():
    import random

    move = _best_repair_move(
        incumbent_basis(),
        lane="heterogeneous_lns",
        window=DEFAULT_WINDOW,
        rng=random.Random(7),
        additions_per_step=8,
        removals_per_addition=4,
    )

    assert move is not None
    assert 0 in move[0]


def test_zero_outer_shell_shifts_reproduce_incumbent():
    basis = outer_shell_basis(0, 0)

    assert basis == incumbent_basis()
    assert coverage_profile(basis, TARGET_COVERAGE).covered_through == 49109


def test_empty_column_lift_is_incumbent():
    assert column_lift_basis([]) == incumbent_basis()


def test_observed_four_column_lift_is_reproduced_exactly():
    basis = column_lift_basis([1, 83, 550, 647])

    assert len(basis) == 360
    assert basis_sha256(basis) == (
        "26f840b8ecff47eb964d48ff1efd14f417416fbcb38d26feeee3b752af27ab0f"
    )
    assert coverage_profile(basis, DEFAULT_WINDOW).covered_through == 47418


def test_zero_column_lift_is_normalized_and_covers_target():
    basis = column_lift_basis([0])
    counts = difference_counts(basis, DEFAULT_WINDOW)

    assert basis[0] == 0
    assert len(basis) == 360
    assert counts[TARGET_COVERAGE] == 1
    assert coverage_profile(basis, DEFAULT_WINDOW).covered_through == 48066


def test_milp_target_condition_matches_zero_column_lift():
    fixed, conditions, residues = build_witness_conditions(TARGET_COVERAGE)
    target_conditions = conditions[TARGET_COVERAGE]
    states = tuple(int(residue == 0) for residue in residues)

    assert TARGET_COVERAGE not in fixed
    assert len(residues) == 90
    assert len(target_conditions) == 1
    assert any(condition_holds(condition, states) for condition in target_conditions)
    assert model_dimensions() == {
        "columns": 90,
        "condition_variables": 16020,
        "conditional_differences": 49104,
        "fixed_differences": 6,
    }


def test_independent_mark_lifts_preserve_incumbent_and_reject_collision():
    import pytest

    assert independent_mark_lift_basis([]) == incumbent_basis()
    with pytest.raises(ValueError, match="collision"):
        independent_mark_lift_basis([0])
    assert len(independent_mark_lift_basis([0, 1])) == 360


def test_repair_pool_contains_incumbent_and_only_targeted_additions():
    incumbent = set(incumbent_basis())
    pool = set(repair_pool())
    additions = pool - incumbent

    assert len(pool) == 657
    assert incumbent <= pool
    assert all(
        any(abs(addition - anchor) in {49110, 49111} for anchor in incumbent)
        for addition in additions
    )


def test_unnormalized_zero_lift_has_target_and_fourteen_earlier_gaps():
    basis = unnormalized_zero_column_lift()
    counts = difference_counts(basis, TARGET_COVERAGE)

    assert len(basis) == 360
    assert counts[TARGET_COVERAGE] == 1
    assert len(seed_gaps()) == 14
    assert seed_gaps()[0] == 48067


def test_lift_subset_partition_has_no_duplicates():
    count = len(selectable_residues())
    subsets = list(
        iter_lift_subsets(
            first_index_start=count - 3,
            first_index_end=count,
            maximum_size=2,
        )
    )

    assert len(subsets) == 6
    assert len(set(subsets)) == len(subsets)
