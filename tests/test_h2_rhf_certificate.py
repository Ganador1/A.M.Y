"""Meaningful numerical identities, malformed inputs, and forged-result checks."""
import copy
import json

import numpy as np
import pytest

from atlas.app.h2_rhf_certificate import h2_rhf_certificate_tool, produce_h2_rhf_certificate
from atlas.app.h2_rhf_verifier import verify_h2_rhf_certificate


@pytest.fixture(scope="module")
def example():
    pytest.importorskip("pyscf")
    return produce_h2_rhf_certificate({"distance_angstrom": "0.74"})


@pytest.mark.parametrize("value", [True, False, None, float("nan"), float("inf"),
                                  "nan", "inf", "0", "-1", "0.2999", "4.0001",
                                  "1/0", "1e9999999", [], {}])
def test_invalid_distances_rejected(value):
    with pytest.raises(ValueError):
        produce_h2_rhf_certificate({"distance_angstrom": value})


@pytest.mark.parametrize("payload", ["[]", "null", "{}", '{"distance":0.74}',
                                     '{"distance_angstrom":0.74,"basis":"6-31g"}',
                                     '{"distance_angstrom":0.74,"distance_bohr":1.4}',
                                     '{"distance_angstrom":0.74,"distance_angstrom":0.8}'])
def test_ambiguous_inputs_return_json_error(payload):
    response = json.loads(h2_rhf_certificate_tool(payload))
    assert response["status"] == "error"
    assert "verification" not in response


@pytest.mark.parametrize("payload", [{"distance_angstrom": "0.3"},
                                     {"distance_angstrom": "4"},
                                     {"distance_bohr": "7/5"}])
def test_full_scope_and_explicit_units_pass(payload):
    pytest.importorskip("pyscf")
    certificate = produce_h2_rhf_certificate(payload)
    audit = verify_h2_rhf_certificate(certificate)
    assert audit["valid"], audit["failures"]
    assert certificate["status"] == "verified_numerical_consistency"
    assert len(json.dumps(certificate, allow_nan=False).encode()) < 48*1024


def test_full_certificate_and_independent_bonding_oracle(example):
    audit = verify_h2_rhf_certificate(example)
    assert audit["valid"]
    assert not audit["rigorous_interval_bound"]
    assert not audit["independent_integral_engine"]
    assert audit["checks"]["bonding_energy_oracle"]["residual"] < 1e-10
    assert audit["checks"]["density_idempotence"]["residual"] < 1e-10
    assert len(example["scf"]["cycle_history"]) == example["scf"]["cycles"]


@pytest.mark.parametrize("path,value", [
    (("state", "total_energy"), -9.),
    (("summary", "total_energy_hartree"), -9.),
    (("summary", "distance_angstrom"), 3.),
    (("state", "electronic_energy"), 9.),
    (("state", "nuclear_repulsion_energy"), .01),
    (("state", "mo_occupations"), [1., 1.]),
    (("state", "mo_energies"), [-1., -2.]),
    (("state", "mo_coefficients"), [[1., 0.], [0., 1.]]),
    (("state", "density"), [[1., 0.], [0., 1.]]),
    (("geometry", "distance_bohr"), 2.),
    (("geometry", "distance_angstrom"), 2.),
    (("geometry", "bohr_to_angstrom"), 1.),
    (("geometry", "elements"), ["He", "H"]),
    (("input", "distance_angstrom"), "0.75"),
    (("model", "method"), "B3LYP"),
    (("model", "basis"), "6-31g"),
    (("model", "electron_count"), True),
    (("scf", "converged"), False),
    (("scf", "energy_tolerance"), float("nan")),
    (("scf", "gradient_tolerance"), True),
    (("scf", "max_cycles"), 1),
    (("scf", "cycle_history"), []),
    (("versions", "pyscf"), ""),
    (("integrals", "kinetic"), [[True, 0.], [0., 1.]]),
    (("integrals", "overlap"), [[1., 2.], [2., 1.]]),
    (("integrals", "electron_repulsion"), [[1.]]),
])
def test_forged_payload_rejected_even_with_passed_flag(example, path, value):
    altered = copy.deepcopy(example)
    altered[path[0]][path[1]] = value
    altered["verification"] = {"valid": True}
    altered["status"] = "verified_numerical_consistency"
    assert not verify_h2_rhf_certificate(altered)["valid"]


def test_forged_integral_and_basis_parameters_rejected(example):
    for change in ("eri", "basis"):
        altered = copy.deepcopy(example)
        if change == "eri":
            altered["integrals"]["electron_repulsion"][0][1][0][0] += .02
        else:
            altered["basis_definition"]["hydrogen_shells_pyscf_format"][0][1][0] += .1
        assert not verify_h2_rhf_certificate(altered)["valid"]


def test_relabelled_coordinates_preserve_geometric_invariant(example):
    altered = copy.deepcopy(example)
    r = altered["geometry"]["distance_bohr"]
    # Proper rotation and translation preserve all AO integrals in this basis.
    altered["geometry"]["coordinates_bohr"] = [[1., 2., 3.], [1.+r, 2., 3.]]
    assert verify_h2_rhf_certificate(altered)["valid"]
    altered["geometry"]["coordinates_bohr"][1][0] += .1
    assert not verify_h2_rhf_certificate(altered)["valid"]


def test_size_and_nonfinite_are_rejected(example):
    altered = copy.deepcopy(example)
    altered["padding"] = "x"*(48*1024)
    assert not verify_h2_rhf_certificate(altered)["valid"]
    altered = copy.deepcopy(example)
    altered["state"]["density"][0][0] = float("inf")
    assert not verify_h2_rhf_certificate(altered)["valid"]


def test_generalized_eigenvalues_match_independent_symmetric_solver(example):
    # Additional independent route: orthogonalize the AO metric explicitly.
    s = np.array(example["integrals"]["overlap"])
    audit = verify_h2_rhf_certificate(example)
    values, vectors = np.linalg.eigh(s)
    x = (vectors/np.sqrt(values))@vectors.T
    energies = np.linalg.eigvalsh(x@np.array(audit["recomputed"]["fock"])@x)
    assert np.allclose(energies, example["state"]["mo_energies"], atol=1e-10, rtol=0)


def test_native_memory_prefix_contains_usable_scoped_result(example):
    prefix = json.dumps(example, separators=(",", ":"))[:500]
    assert '"status":"verified_numerical_consistency"' in prefix
    assert '"total_energy_hartree":' in prefix
    assert '"distance_angstrom":' in prefix
    assert "shared AO integrals" in prefix
