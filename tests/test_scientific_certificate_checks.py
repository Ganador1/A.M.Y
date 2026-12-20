"""Real small domain certificates, exact external binding and forged displays."""
import copy
import hashlib
import json
from fractions import Fraction
from unittest.mock import patch

import pytest

from core.execution_evidence import EvidenceRun, verify_run
from core.scientific_certificate_checks import check_scientific_certificate


@pytest.fixture(scope="module")
def h2():
    pytest.importorskip("pyscf")
    from atlas.app.h2_rhf_certificate import produce_h2_rhf_certificate
    return produce_h2_rhf_certificate({"distance_angstrom": "0.74"})


@pytest.fixture(scope="module")
def ssh():
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    request = {"hoppings": ["1", "2", "1"], "threshold": "1", "iterations": 0}
    return request, json.loads(ssh_gap_certificate(json.dumps(request)))


@pytest.fixture(scope="module")
def population():
    from atlas.app.population_selection_certificate import produce_population_selection_certificate
    request = {"p0": "1/4", "wAA": "1", "wAa": "1/2", "waa": "1/4", "generations": 3}
    return request, produce_population_selection_certificate(request)


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def test_unknown_tool_does_not_claim_audit_or_import_backend():
    assert check_scientific_certificate("unregistered", "not JSON") is None
    assert check_scientific_certificate(None, {}) is None


@pytest.mark.parametrize("name", ["h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate"])
@pytest.mark.parametrize("output", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e999}', "[]", "null", "Error: unavailable", {}, b"\xff"])
def test_malformed_json_fails_closed_without_summary(name, output):
    audit = check_scientific_certificate(name, output)
    assert not audit["valid"] and audit["summary"] is None and audit["errors"]


def test_h2_original_verifier_result_and_exact_input_binding(h2):
    from atlas.app.h2_rhf_verifier import verify_h2_rhf_certificate, BOHR_ANGSTROM
    audit = check_scientific_certificate("h2_rhf_certificate", json.dumps(h2), expected_input={"distance_angstrom":"37/50"})
    assert audit["valid"] and audit["input_bound"], audit
    assert audit["verification"] == verify_h2_rhf_certificate(h2)
    assert audit["summary"]["total_energy_hartree"] == h2["state"]["total_energy"]
    assert audit["summary"]["distance_angstrom_input_exact"] == "37/50"
    equivalent_bohr = Fraction(37,50)/Fraction(str(BOHR_ANGSTROM))
    assert check_scientific_certificate("h2_rhf_certificate", h2, expected_input={"distance_bohr":str(equivalent_bohr)})["input_bound"]
    wrong = check_scientific_certificate("h2_rhf_certificate", h2, expected_input={"distance_angstrom":"0.8"})
    assert not wrong["valid"] and not wrong["input_bound"] and wrong["summary"] is None
    assert wrong["verification"]["valid"] is True  # different valid instance


@pytest.mark.parametrize("path,value", [
    (("state","total_energy"), -9.), (("verification","rigorous_interval_bound"), True),
    (("verification","valid"), 1), (("model","assumptions"), []),
    (("model","physical_truth"), True), (("summary","scope"), "global minimum proven"),
])
def test_h2_forged_envelope_signals_or_results_rejected(h2, path, value):
    c = copy.deepcopy(h2); c[path[0]][path[1]] = value
    audit = check_scientific_certificate("h2_rhf_certificate", c)
    assert not audit["valid"] and audit["summary"] is None


def test_ssh_original_bool_request_binding_and_threshold(ssh):
    request, cert = ssh
    audit = check_scientific_certificate("ssh_gap_certificate", cert, expected_input=json.dumps(request))
    assert audit["valid"] and audit["input_bound"] and audit["verification"] is True, audit
    assert audit["summary"]["site_count"] == 4
    assert audit["summary"]["gap_squared_lower"] == cert["certificate"]["gap_squared_lower"]
    assert audit["summary"]["threshold"]["verdict"] == cert["threshold"]["verdict"]
    for changes in ({"hoppings":[2,1,1]}, {"threshold":"2"}, {"iterations":1}, {"strategy":"auto"}):
        wrong = check_scientific_certificate("ssh_gap_certificate", cert, expected_input={**request,**changes})
        assert wrong["verification"] is True and not wrong["valid"] and wrong["summary"] is None


@pytest.mark.parametrize("attack", ["count", "bool_count", "hash", "hops_hash", "display", "display_certified",
                                   "threshold", "threshold_quantity", "bound_rehash", "hops_rehash",
                                   "schema_bool", "scope", "missing_witness", "noncanonical_pair"])
def test_ssh_tamper_rehash_and_float_display_rejected(ssh, attack):
    _, original = ssh; cert = copy.deepcopy(original)
    if attack == "count": cert["site_count"] = 6
    elif attack == "bool_count": cert["site_count"] = True
    elif attack == "hash": cert["certificate_sha256"] = "0"*64
    elif attack == "hops_hash": cert["hoppings_sha256"] = "0"*64
    elif attack == "display": cert["approximations"]["gap_squared_lower"] = 9.
    elif attack == "display_certified": cert["approximations"]["certified"] = True
    elif attack == "threshold": cert["threshold"]["verdict"] = "universal_topological_phase"
    elif attack == "threshold_quantity": cert["threshold"]["quantity"] = "gap squared"
    elif attack == "schema_bool": cert["schema_version"] = True
    elif attack == "scope": cert["scope_notes"] = ["proved topology"]
    elif attack == "missing_witness": cert["certificate"]["witness"].pop()
    elif attack == "noncanonical_pair": cert["certificate"]["hoppings"][0] = ["0x2","0x2"]
    elif attack == "bound_rehash": cert["certificate"]["gap_squared_lower"] = ["0x9","0x1"]
    else: cert["certificate"]["hoppings"][0] = ["0x3","0x1"]
    if attack in {"bound_rehash","hops_rehash","missing_witness","noncanonical_pair"}:
        cert["certificate_sha256"] = _hash(cert["certificate"])
        cert["hoppings_sha256"] = _hash(cert["certificate"]["hoppings"])
    audit = check_scientific_certificate("ssh_gap_certificate", cert)
    assert not audit["valid"] and audit["summary"] is None, audit


def test_ssh_auto_strategy_valid_without_recomputing_producer():
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    request = {"hoppings":[1,2,1,2,1], "strategy":"auto"}
    output = ssh_gap_certificate(json.dumps(request))
    with patch("atlas.app.ssh_certificate_tool.ssh_gap_certificate", side_effect=AssertionError("producer recomputed")):
        audit = check_scientific_certificate("ssh_gap_certificate", output, expected_input=request)
    assert audit["valid"] and audit["input_bound"], audit


@pytest.mark.parametrize("threshold,verdict", [("0","proven_above"), ("1","inconclusive"), ("2","proven_below_or_equal")])
def test_ssh_threshold_branches_use_exact_squared_inequalities(threshold, verdict):
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    request = {"hoppings":[1,2,1],"iterations":0,"threshold":threshold}
    audit = check_scientific_certificate("ssh_gap_certificate", ssh_gap_certificate(json.dumps(request)), expected_input=request)
    assert audit["valid"] and audit["summary"]["threshold"]["verdict"] == verdict


def test_ssh_display_underflow_zero_remains_a_positive_exact_bound():
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    request = {"hoppings":["1/100000000000000000000",1]*9+["1/100000000000000000000"], "iterations":0}
    cert = json.loads(ssh_gap_certificate(json.dumps(request)))
    assert cert["approximations"]["gap_squared_lower"] == 0.0
    audit = check_scientific_certificate("ssh_gap_certificate",cert,expected_input=request)
    assert audit["valid"] and audit["summary"]["gap_squared_lower"][0] != "0x0", audit
    assert audit["summary"]["display"]["certified"] is False


def test_h2_exact_binding_is_stricter_than_numerical_geometry_tolerance(h2):
    from atlas.app.h2_rhf_verifier import verify_h2_rhf_certificate
    altered = copy.deepcopy(h2)
    altered["input"]["distance_angstrom"] = "740000000000001/1000000000000000"
    altered["verification"] = verify_h2_rhf_certificate(altered)
    assert altered["verification"]["valid"]
    audit = check_scientific_certificate("h2_rhf_certificate", altered, expected_input={"distance_angstrom":"0.74"})
    assert audit["verification"]["valid"] and not audit["valid"] and not audit["input_bound"]


def test_population_summary_is_derived_exactly_and_scope_limited(population):
    request, cert = population
    audit = check_scientific_certificate("population_selection_certificate", cert, expected_input=request)
    assert audit["valid"] and audit["input_bound"], audit
    assert audit["summary"]["p_initial"] == "1/4"
    assert audit["summary"]["p_final"] == "8/11"
    assert audit["summary"]["trajectory_trend"] == "nondecreasing"
    assert audit["summary"]["delta_p"] == "21/44"
    assert not any(audit[k] for k in ("scientific_truth_verified","novelty_verified","authenticated"))
    wrong = check_scientific_certificate("population_selection_certificate", cert, expected_input={**request,"p0":"1/3"})
    assert wrong["verification"]["valid"] is True and not wrong["valid"] and wrong["summary"] is None
    altered = copy.deepcopy(cert); altered["summary"]["p_final"] = "1"
    assert not check_scientific_certificate("population_selection_certificate", altered)["valid"]


@pytest.mark.parametrize("name", ["h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate"])
def test_caps_enforced_before_backend(name):
    assert not check_scientific_certificate(name, '{"x":"' + 'x'*(256*1024) + '"}')["valid"]


def test_one_span_each_keeps_original_domain_output_and_json_input(h2, ssh, population, tmp_path):
    run = EvidenceRun(tmp_path/"receipts", metadata={"origin":"local_test"})
    items = [("h2_rhf_certificate", h2), ("ssh_gap_certificate",ssh[1]), ("population_selection_certificate",population[1])]
    with run.activate():
        audits = [check_scientific_certificate(name, cert) for name,cert in items]
    assert all(a["valid"] for a in audits), audits
    assert all(not a["input_bound"] for a in audits)
    events = [json.loads(line) for line in run.events_path.read_text().splitlines()]
    begin = [e for e in events if e["kind"] == "atlas.certificate_verification.begin"]
    end = [e for e in events if e["kind"] == "atlas.certificate_verification.end"]
    assert len(begin) == len(end) == 3
    for start,stop,(name,cert),audit in zip(begin,end,items,audits):
        assert json.loads((run.path/start["payload"]["path"]).read_bytes())["input"] == {"tool_name":name,"certificate":cert}
        assert json.loads((run.path/stop["payload"]["path"]).read_bytes())["output"] == audit["verification"]
    seal = run.seal()
    assert verify_run(run.path, expected_root=seal["root_sha256"])["integrity_verified"]
