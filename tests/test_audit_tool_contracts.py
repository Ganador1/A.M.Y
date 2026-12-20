"""Offline tests of the QA oracles and the explicit execution boundary."""
import importlib.util
from pathlib import Path
import socket
import subprocess
import sys

import pytest

SOURCE = Path(__file__).resolve().parents[1]/"scripts/diagnostics/audit_tool_contracts.py"
spec = importlib.util.spec_from_file_location("amy_contract_audit", SOURCE)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
BY_ID = {case.id: case for case in module.CASES}


def test_case_names_unique_and_all_execution_targets_have_literal_inputs():
    assert len(BY_ID) == len(module.CASES)
    assert all(case.inputs and all(isinstance(value, str) for value in case.inputs) for case in module.CASES)
    assert all(0 < case.timeout_seconds <= 15 for case in module.CASES)
    assert all(not case.tool.startswith(("service_", "evidence_corroborate_")) for case in module.CASES)


@pytest.mark.parametrize("case", module.CASES, ids=lambda case: case.id)
def test_every_oracle_rejects_missing_or_placeholder_evidence(case):
    assert not module.assess(case, ["unrelated placeholder"]*len(case.inputs))["passed"]
    assert not module.assess(case, [])["passed"]


@pytest.mark.parametrize("case_id,text", [
    ("population_variance", "Variance: 1.250000"),
    ("pearson_perfect", "Pearson correlation coefficient: 1.000000 (n=4)"),
    ("water_formula", "Molecular weight of H2O: 18.015 g/mol"),
    ("grouped_formula", "Error: parentheses unsupported"),
    ("grouped_formula", "Molecular weight of Ca(OH)2: 74.092 g/mol"),
    ("formula_case_preservation", "Molecular Weight: 58.44 g/mol"),
    ("dna_counts_complement", "Length: 6 bp; A=2, T=1, G=1, C=2; GC content: 50.0%; Reverse complement: GTACGT"),
    ("small_prime_gap", "Number of primes: 10; Mean gap: 3.0000; Max gap: 6"),
])
def test_closed_form_cases_accept_hand_computed_answers(case_id, text):
    assert module.assess(BY_ID[case_id], [text])["passed"]


@pytest.mark.parametrize("case_id,text", [
    ("grouped_formula", "Molecular weight of Ca(OH)2: 57.085 g/mol"),
    ("formula_case_preservation", "Molecular Weight: 38.02 g/mol"),
    ("population_variance", "Variance: 1.666667"),
    ("pearson_constant", "Pearson correlation coefficient: nan (n=4)"),
    ("protein_empty", "Protein Properties (0 residues): Molecular weight: 18.0 Da"),
    ("hydrogen_negative_n", "Hydrogen atom energy level n=-2: E_-2 = -3.4000 eV"),
])
def test_plausible_but_invalid_results_are_not_accepted(case_id, text):
    assert not module.assess(BY_ID[case_id], [text])["passed"]


def test_guard_blocks_network_and_process_without_performing_them():
    original = subprocess.Popen
    attempts = []
    with module.offline_guard(attempts):
        with pytest.raises(RuntimeError):
            socket.create_connection(("provider.invalid", 443))
        with pytest.raises(RuntimeError):
            subprocess.Popen(["must-never-execute"])
    assert subprocess.Popen is original and len(attempts) == 2


def test_unknown_service_has_fixture_but_no_invented_executable_contract():
    proposal = module.proposal({"name": "service_unknown", "domain": "medicine", "input_format": "json"})
    assert proposal["status"] == "needscontract"
    assert proposal["candidate_input"] is None and proposal["cases"] == []
    assert "synthetic" in proposal["safe_fixture"].lower()


def test_audit_waves_partition_cases_without_implicitly_retesting_core():
    core = {case.id for case in module.selected_cases("core")}
    boundaries = {case.id for case in module.selected_cases("boundaries")}
    assert core.isdisjoint(boundaries) and core | boundaries == set(BY_ID)
    assert len(core) == 33 and len(boundaries) == 14
    with pytest.raises(ValueError):
        module.selected_cases("unknown")


def test_euler_trace_oracle_checks_arithmetic_not_only_correct_final_number():
    case = BY_ID["tetrahedron_euler_trace"]
    correct = "computation: χ = +4·(-1)^0 + +6·(-1)^1 + +4·(-1)^2\nresult: χ = 2"
    incorrect = "computation: χ = +4·(-1)^0 + -6·(-1)^1 + +4·(-1)^2\nresult: χ = 2"
    assert module.assess(case, [correct])["passed"]
    assert not module.assess(case, [incorrect])["passed"]


@pytest.mark.parametrize("text", ["Sequence Analyzer Error: negative length", "Symbolic Calculus Error: bad order"])
def test_adapter_named_errors_are_recognized(text):
    assert module.rejection(text)


def test_blocked_operation_retains_code_sites_without_arguments():
    attempts = []
    with module.offline_guard(attempts), pytest.raises(RuntimeError):
        socket.getaddrinfo("private-host-token", 443)
    assert attempts[0]["call_sites"]
    assert "private-host-token" not in repr(attempts)
    assert all(set(site) == {"file", "line", "function"} for site in attempts[0]["call_sites"])
