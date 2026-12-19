from math import gcd

from cognition.math_discovery import affine_residues, exact_difference_basis_metrics
from scripts.diagnostics.search_singer_difference_bases import (
    consecutive_prefix_and_shift,
    find_singer_recipe,
)


def test_affine_shift_bitset_matches_brute_force_on_small_singer_set():
    q = 3
    modulus = q * q + q + 1
    _linear, _constant, seed = find_singer_recipe(q)

    for multiplier in range(1, modulus):
        if gcd(multiplier, modulus) != 1:
            continue
        scaled = sorted({multiplier * value % modulus for value in seed})
        prefix, shift = consecutive_prefix_and_shift(scaled, modulus)
        brute = []
        for candidate_shift in range(modulus):
            residues = affine_residues(
                scaled,
                modulus=modulus,
                multiplier=1,
                shift=candidate_shift,
            )
            metrics = exact_difference_basis_metrics(residues)
            brute.append(metrics.get("covered_through", 0))

        assert prefix == max(brute)
        assert brute[shift] == prefix
