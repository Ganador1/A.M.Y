from fractions import Fraction

import numpy as np
import pytest

from atlas.app.ssh_spectral_certificate import (
    certified_gap_squared, classify_gap_threshold, inverse_gram_action,
    verify_gap_certificate,
)
from atlas.app.ssh_disorder_benchmark import frontier_metrics


def test_exact_recurrence_matches_independent_dense_rational_inverse():
    import sympy as sp
    t = [Fraction(k, 10) for k in [7, 13, 8, 12, 9, 11, 6]]
    x = [Fraction(k) for k in [1, 3, 2, 7]]
    B = sp.diag(*t[::2])
    for i, value in enumerate(t[1::2]):
        B[i + 1, i] = -value
    C = B.inv()
    expected = C.T * C * sp.Matrix(x)
    assert inverse_gram_action(t, x) == list(expected)


@pytest.mark.parametrize("seed", range(12))
def test_exact_gap_bounds_enclose_independent_dense_spectrum(seed):
    rng = np.random.default_rng(seed)
    t = [Fraction(int(k), 20) for k in rng.integers(5, 35, 15)]
    c = certified_gap_squared(t)
    v = np.asarray(t, dtype=float)
    e = np.linalg.eigvalsh(np.diag(-v, 1) + np.diag(-v, -1))
    gap_squared = (e[8] - e[7]) ** 2
    assert float(c["gap_squared_lower"]) * (1 - 1e-10) <= gap_squared
    assert gap_squared <= float(c["gap_squared_upper"]) * (1 + 1e-10)


def test_unresolved_gap_has_strictly_positive_exact_bounds():
    t = [Fraction(1, 2) if i % 2 == 0 else Fraction(3, 2) for i in range(159)]
    c = certified_gap_squared(t)
    assert 0 < c["gap_squared_lower"] <= c["gap_squared_upper"] < Fraction(1, 10**70)
    assert c["gap_squared_upper"] / c["gap_squared_lower"] < Fraction(1000001, 1000000)
    assert classify_gap_threshold(c, Fraction(1, 10**30)) == "proven_below_or_equal"
    assert classify_gap_threshold(c, 0) == "proven_above"


def test_interval_straddling_threshold_is_inconclusive():
    c = certified_gap_squared([1, 1, 1], witness=[1, 1])
    assert c["gap_squared_lower"] == Fraction(4, 3)
    assert c["gap_squared_upper"] == 2
    assert classify_gap_threshold(c, Fraction(5, 4)) == "inconclusive"


def test_gap_bounds_pass_independent_exact_principal_minor_oracle():
    import sympy as sp
    t = [Fraction(k, 10) for k in [7, 13, 8, 12, 9, 11, 6]]
    certificate = certified_gap_squared(t, witness=[1, 3, 2, 7])
    B = sp.diag(*t[::2])
    for i, value in enumerate(t[1::2]):
        B[i + 1, i] = -value
    gram = B.T * B
    n = B.rows
    # Sylvester's criterion independently bounds the smallest eigenvalue.
    # Strict slack on the lower bound avoids an equality/semidefinite case.
    lower = sp.Rational(certificate["gap_squared_lower"] / 4) * sp.Rational(999, 1000)
    upper = sp.Rational(certificate["gap_squared_upper"] / 4)
    assert all((gram - lower * sp.eye(n))[:j, :j].det() > 0 for j in range(1, n + 1))
    assert any((gram - upper * sp.eye(n))[:j, :j].det() <= 0 for j in range(1, n + 1))


@pytest.mark.parametrize("field,value", [
    ("gap_squared_upper", 0),
    ("gap_squared_lower", 100),
    ("gap_squared_upper", float("nan")),
    ("gap_squared_lower", True),
    ("hoppings", [2, 1, 1]),
    ("witness", [1, 3]),
    ("witness", [1, 0]),
    ("witness", [1]),
    ("witness", None),
    ("scope", "diagonal_disorder"),
    ("method", "approximation"),
])
def test_altered_certificate_cannot_authorize_a_proven_verdict(field, value):
    c = certified_gap_squared([1, 1, 1], witness=[1, 1])
    assert verify_gap_certificate(c)
    c[field] = value
    assert not verify_gap_certificate(c)
    with pytest.raises(ValueError, match="invalid gap certificate"):
        classify_gap_threshold(c, 0)


@pytest.mark.parametrize("malformed", [None, {}, {"scope": "wrong"}, [1, 2]])
def test_malformed_certificate_is_rejected(malformed):
    assert not verify_gap_certificate(malformed)
    with pytest.raises(ValueError, match="invalid gap certificate"):
        classify_gap_threshold(malformed, 0)


@pytest.mark.parametrize("threshold", [True, False, float("nan"), float("inf"), -1, None, "x"])
def test_invalid_threshold_has_consistent_value_error(threshold):
    c = certified_gap_squared([1, 1, 1])
    with pytest.raises(ValueError, match="threshold must be a non-negative finite number"):
        classify_gap_threshold(c, threshold)


def test_lossless_rational_string_certificate_is_accepted():
    c = certified_gap_squared([1, 1, 1], witness=[1, 1])
    for field in ["witness", "hoppings"]:
        c[field] = [str(value) for value in c[field]]
    for field in ["gap_squared_lower", "gap_squared_upper"]:
        c[field] = str(c[field])
    assert verify_gap_certificate(c)
    assert classify_gap_threshold(c, "0") == "proven_above"


@pytest.mark.parametrize("t", [[1, 2], [1, 0, 1], [1, float('nan'), 1], [1, float('inf'), 1]])
def test_invalid_hamiltonians_are_rejected(t):
    with pytest.raises(ValueError):
        certified_gap_squared(t)


def test_projector_metric_is_invariant_under_doublet_basis_rotation(monkeypatch):
    n = 40
    t = np.array([0.8 if k % 2 == 0 else 1.2 for k in range(n - 1)])
    original = np.linalg.eigh
    base = frontier_metrics(np.zeros(n), t, 2)

    def rotated(h):
        e, v = original(h)
        # Deliberately change basis in the selected two-dimensional subspace.
        # Not asserted to be eigenvectors of this resolved finite Hamiltonian.
        q = np.array([[1, -1], [1, 1]]) / np.sqrt(2)
        v[:, n//2-1:n//2+1] = v[:, n//2-1:n//2+1] @ q
        return e, v

    monkeypatch.setattr(np.linalg, "eigh", rotated)
    changed = frontier_metrics(np.zeros(n), t, 2)
    assert changed["projector_ipr"] == pytest.approx(base["projector_ipr"], abs=1e-14)
    assert changed["edge_weight"] == pytest.approx(base["edge_weight"], abs=1e-14)
    assert changed["ipr"] > 1.99 * base["ipr"]
    assert base["ipr_basis_excess"] < 1e-14
    assert not base["chiral_pair_basis_warning"]
    assert changed["chiral_pair_basis_warning"]
    # The equality is a chiral-symmetry invariant; onsite terms invalidate it.
    broken = frontier_metrics(np.full(n, .01), t, 2)
    assert not broken["chiral_pair_basis_warning"]
