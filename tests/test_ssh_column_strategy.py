"""Exact dense oracles and bounded-output contracts for optional SSH auto."""
from fractions import Fraction as F
import json
import random

import pytest

from atlas.app import ssh_certificate_tool as adapter
from atlas.app.ssh_column_witness import balanced_witness, column_witness, scan_columns
from atlas.app.ssh_spectral_certificate import certified_gap_squared, verify_gap_certificate


def dense_gram(hoppings):
    """Gauss-Jordan inverse oracle, independent of Green-kernel recurrences."""
    a, b = hoppings[::2], hoppings[1::2]
    n = len(a)
    rows = [[(a[i] if i == j else -b[j] if i == j + 1 else F(0))
             for j in range(n)] + [F(i == j) for j in range(n)] for i in range(n)]
    for k in range(n):
        divisor = rows[k][k]
        rows[k] = [value / divisor for value in rows[k]]
        for i in range(n):
            if i != k:
                factor = rows[i][k]
                rows[i] = [value - factor * pivot for value, pivot in zip(rows[i], rows[k])]
    inverse = [row[n:] for row in rows]
    return [[sum((inverse[k][i] * inverse[k][j] for k in range(n)), F(0))
             for j in range(n)] for i in range(n)]


def dense_ratios(matrix, witness):
    return [sum((value * x for value, x in zip(row, witness)), F(0)) / divisor
            for row, divisor in zip(matrix, witness)]


def relative_width(certificate):
    return certificate["gap_squared_upper"] / certificate["gap_squared_lower"] - 1


@pytest.mark.parametrize("n", range(2, 7))
def test_columns_and_balancing_agree_with_independent_rational_dense_oracle(n):
    rng = random.Random(20260906 + n)
    for _ in range(3):
        hops = [F(rng.randint(1, 7), rng.randint(1, 5)) for _ in range(2 * n - 1)]
        matrix = dense_gram(hops)
        scan = scan_columns(hops)
        widths = []
        upper_bounds = []
        for k, column in enumerate(scan["columns"]):
            witness = column_witness(scan, k)
            assert witness == [row[k] / matrix[0][k] for row in matrix]
            ratios = dense_ratios(matrix, witness)
            assert column["rho_lower"] == min(ratios) == ratios[k]
            assert column["rho_upper"] == max(ratios) == max(ratios[0], ratios[-1])
            widths.append(max(ratios) / min(ratios))
            upper_bounds.append(max(ratios))
        assert scan["best_index"] == min(range(n), key=widths.__getitem__)
        balanced = balanced_witness(scan)
        ratios = dense_ratios(matrix, balanced)
        assert balanced[0] == 1 and min(balanced) > 0
        assert max(ratios) == max(ratios[0], ratios[-1]) <= min(upper_bounds)
        certificate = certified_gap_squared(hops, witness=balanced)
        assert certificate["gap_squared_lower"] == 4 / max(ratios)
        assert certificate["gap_squared_upper"] == 4 / min(ratios)


def test_auto_repairs_interior_small_gap_that_float_witness_does_not_resolve():
    hops = ["1" if i % 2 == 0 else "1/10000" for i in range(79)]
    hops[76] = "1/1000000000000"
    request = {"hoppings": hops, "threshold": "1/1000000"}
    baseline = json.loads(adapter.ssh_gap_certificate(json.dumps(request)))
    raw = adapter.ssh_gap_certificate(json.dumps({**request, "strategy": "auto"}))
    result = json.loads(raw)
    before = adapter.decode_gap_certificate(baseline["certificate"])
    after = adapter.decode_gap_certificate(result["certificate"])
    assert relative_width(before) > 10**23
    assert relative_width(after) < F(1, 10**20)
    assert baseline["threshold"]["verdict"] == "inconclusive"
    assert result["threshold"]["verdict"] == "proven_below_or_equal"
    assert result["strategy_requested"] == "auto"
    assert result["strategy_used"] in {"column", "balanced_columns"}
    assert len(raw.encode()) <= 49152
    assert verify_gap_certificate(after)
    assert after["hoppings"] == [F(value) for value in hops]


def test_default_float_output_is_unchanged_and_does_not_load_column_proposals(monkeypatch):
    import atlas.app.ssh_column_witness as helper

    def unexpected(*args):
        raise AssertionError("float strategy must not request column proposals")

    monkeypatch.setattr(helper, "column_witness_candidates", unexpected)
    default = adapter.ssh_gap_certificate('{"hoppings":[1,1,1]}')
    explicit = adapter.ssh_gap_certificate('{"hoppings":[1,1,1],"strategy":"float"}')
    assert default == explicit
    assert "strategy_requested" not in json.loads(default)


@pytest.mark.parametrize("limit_choice", ["nothing", "column", "float", "balanced_columns"])
def test_auto_selects_narrowest_complete_certificate_that_fits(monkeypatch, limit_choice):
    hops = [F(1)] * 3
    scan = scan_columns(hops)
    candidates = {
        "float": certified_gap_squared(hops),
        "column": certified_gap_squared(hops, witness=column_witness(scan, scan["best_index"])),
        "balanced_columns": certified_gap_squared(hops, witness=balanced_witness(scan)),
    }
    lengths = {
        name: len(adapter._serialize_certificate(
            certificate, iterations=4, threshold=F(1), strategy_requested="auto", strategy_used=name,
        ).encode()) for name, certificate in candidates.items()
    }
    # The tightest certificate is largest here; a size-oblivious selector fails.
    assert lengths["column"] < lengths["float"] < lengths["balanced_columns"]
    limit = min(lengths.values()) - 1 if limit_choice == "nothing" else lengths[limit_choice]
    monkeypatch.setattr(adapter, "_MAX_OUTPUT_BYTES", limit)
    response = adapter.ssh_gap_certificate('{"hoppings":[1,1,1],"strategy":"auto","threshold":1}')
    eligible = {name: certificate for name, certificate in candidates.items() if lengths[name] <= limit}
    if not eligible:
        assert response.startswith("Error:")
        return
    result = json.loads(response)
    expected = min(eligible, key=lambda name: relative_width(eligible[name]))
    exact = adapter.decode_gap_certificate(result["certificate"])
    assert result["strategy_used"] == expected
    assert exact == eligible[expected]
    assert len(response.encode()) <= limit
    assert verify_gap_certificate(exact)


def test_maximum_chain_falls_back_to_float_when_exact_column_witnesses_are_too_large():
    hops = ["1/2" if i % 2 == 0 else "3/2" for i in range(511)]
    request = {"hoppings": hops, "threshold": 0}
    baseline = json.loads(adapter.ssh_gap_certificate(json.dumps(request)))
    raw = adapter.ssh_gap_certificate(json.dumps({**request, "strategy": "auto"}))
    result = json.loads(raw)
    assert result["strategy_used"] == "float"
    assert result["certificate"] == baseline["certificate"]
    assert result["certificate_sha256"] == baseline["certificate_sha256"]
    assert result["threshold"]["verdict"] == "proven_above"
    assert len(raw.encode()) <= 49152
    assert verify_gap_certificate(adapter.decode_gap_certificate(result["certificate"]))


def test_auto_certificate_still_rejects_tampering():
    result = json.loads(adapter.ssh_gap_certificate('{"hoppings":[1,1,1],"strategy":"auto"}'))
    certificate = adapter.decode_gap_certificate(result["certificate"])
    assert verify_gap_certificate(certificate)
    certificate["gap_squared_lower"] += 1
    assert not verify_gap_certificate(certificate)


@pytest.mark.parametrize("strategy", [True, False, None, 0, 1.0, [], {}, "AUTO", "column", "balanced_columns"])
def test_rejects_unsupported_strategy_types_and_values(strategy):
    response = adapter.ssh_gap_certificate(json.dumps({"hoppings": [1, 1, 1], "strategy": strategy}))
    assert response.startswith("Error: strategy must be")


@pytest.mark.parametrize("payload", [
    {"hoppings": [1, 1, 1], "onsite": [0, 0, 0, 0]},
    {"hoppings": [True, 1, 1]}, {"hoppings": [1, 1]},
    {"hoppings": [1] * 513}, {"hoppings": [2**128, 1, 1]},
    {"hoppings": [1, 1, 1], "iterations": True},
    {"hoppings": [1, 1, 1], "threshold": float("inf")},
])
def test_auto_preserves_input_scope_and_budgets(payload):
    response = adapter.ssh_gap_certificate(json.dumps({**payload, "strategy": "auto"}))
    assert response.startswith("Error:")


@pytest.mark.parametrize("hops", [[1, 1], [1] * 513, [True, 1, 1], [1.0, 1, 1],
                                   [F(0), 1, 1], [F(-1), 1, 1], [2**128, 1, 1]])
def test_arithmetic_helper_rejects_inputs_outside_its_exact_bounded_contract(hops):
    with pytest.raises(ValueError):
        scan_columns(hops)
