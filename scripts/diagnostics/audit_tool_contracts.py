#!/usr/bin/env python3
"""Bounded operator-selected Atlas QA; never a discovery or model experiment.

Only explicitly source-inspected local tools in CASES can execute. Remaining
descriptors receive proposed synthetic fixtures and an honest coverage status.
Network connections/DNS and child process creation are blocked during probes.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import inspect
import json
import math
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@dataclass(frozen=True)
class Case:
    id: str
    tool: str
    inputs: tuple[str, ...]
    oracle: str
    expected: dict
    contract: str
    scope: str = "Only these supplied synthetic inputs; not general tool certification."
    timeout_seconds: int = 15


def fields(**items):
    return {"fields": [{"pattern": pattern, "value": value, "atol": tolerance}
                        for pattern, (value, tolerance) in items.items()]}


CASES = [
    Case("solve_quadratic", "sympy_solve_equation", ("x**2=4",), "contains", {"text": "Solutions: [-2, 2]"}, "The roots of x²−4 are exactly −2 and 2."),
    Case("simplify_identity", "sympy_simplify", ("sin(x)**2+cos(x)**2",), "contains", {"text": "Simplified: 1"}, "Pythagorean trigonometric identity."),
    Case("polynomial_derivative", "sympy_derivative", ("x**3,x",), "contains", {"text": "Derivative: 3*x**2"}, "Power rule for a polynomial."),
    Case("polynomial_integral", "sympy_integrate", ("x**2,x",), "contains", {"text": "Integral: x**3/3"}, "Displayed antiderivative differentiates to x²; arbitrary additive constant is implicit."),
    Case("small_prime", "sympy_prime_analysis", ("is_prime:97",), "contains", {"text": "97 is prime: True"}, "Trial division through sqrt(97) has no divisor."),
    Case("population_variance", "numpy_statistics", ("var:[1,2,3,4]",), "fields", fields(**{r"Variance:\s*([-+\d.eE]+)": (1.25, 5e-7)}), "Population variance (denominator n) of 1,2,3,4 is 5/4."),
    Case("statistics_nonfinite", "numpy_statistics", ("mean:[1e309,2]",), "reject", {}, "Non-finite input must be rejected or explicitly declared invalid, not returned as a usable mean."),
    Case("statistics_empty", "numpy_statistics", ("mean:[]",), "reject", {}, "Empty data have no defined arithmetic mean."),
    Case("pearson_perfect", "numpy_correlation", ("[1,2,3,4];[2,4,6,8]",), "fields", fields(**{r"coefficient:\s*([-+\d.eE]+)": (1., 5e-7)}), "Positive affine transformation has Pearson correlation 1."),
    Case("pearson_constant", "numpy_correlation", ("[1,1,1,1];[2,3,4,5]",), "reject", {}, "Zero variance makes correlation undefined; require explicit rejection/undefined status."),
    Case("correlation_backend_constant", "correlation_analysis", ("[1,1,1,1];[2,3,4,5]",), "reject", {}, "Same zero-variance control for the alternative correlation adapter."),
    Case("sampling_repeat", "numpy_distribution", ("normal:8,0,1,42", "normal:8,0,1,42"), "repeat", {}, "Identical explicit seed and parameters must reproduce the exact output; no distribution-fit inference.", "Reproducibility only; this case does not validate the Gaussian generator statistically."),
    Case("dna_counts_complement", "dna_analyzer", ("ACGTAC",), "contains_all", {"texts": ["Length: 6 bp", "A=2, T=1, G=1, C=2", "GC content: 50.0%", "Reverse complement: GTACGT"]}, "Direct symbol counts and reverse/complement of a six-base synthetic string."),
    Case("dna_ambiguous_base_rejected", "dna_analyzer", ("ACGTN",), "reject", {"reason_pattern": "ambiguous"}, "Reject unresolved N explicitly instead of crashing or inventing its GC/Tm contribution.", "Updated supported domain is canonical A,T,C,G; the earlier source-admitted-N failure remains retained in run-01."),
    Case("protein_single_alanine", "protein_properties", ("A",), "fields", fields(**{r"Molecular weight:\s*([-+\d.eE]+)": (89.1, .05)}), "Single alanine under the adapter's declared coarse mass convention; no peptide-water subtraction."),
    Case("protein_empty", "protein_properties", ("",), "reject", {}, "An empty peptide must not be assigned a positive molecular mass."),
    Case("protein_unknown_residue", "protein_properties", ("AX",), "reject", {}, "Unknown residues must not silently receive zero mass and hydropathy."),
    Case("water_formula", "molecular_weight_calc", ("H2O",), "fields", fields(**{r"H2O:\s*([-+\d.eE]+)": (18.015, .0005)}), "2×1.008 + 15.999 under the explicitly used atomic-weight convention."),
    Case("grouped_formula", "molecular_weight_calc", ("Ca(OH)2",), "reject_or_fields", fields(**{r"Ca\(OH\)2:\s*([-+\d.eE]+)": (74.092, .0005)}), "Either reject unsupported parentheses or account for Ca+2O+2H; never silently ignore the multiplier."),
    Case("formula_trailing_junk", "molecular_weight_calc", ("H2Ogarbage",), "reject", {}, "Consume the entire formula or reject it; a valid prefix is insufficient."),
    Case("formula_case_preservation", "computational_chemistry", ("analyze_molecule:NaCl",), "reject_or_fields", fields(**{r"Molecular Weight:\s*([-+\d.eE]+)": (58.443, .005)}), "Either reject unsupported NaCl or preserve element capitalization and compute its declared atomic-weight sum.", "Only formula mass is tested; heuristic LogP/donor/rotatable-bond estimates are not validated."),
    Case("hydrogen_n2", "quantum_energy_levels", ("hydrogen:2",), "fields", fields(**{r"E_2\s*=\s*([-+\d.eE]+)": (-3.4, .00005)}), "E₂=−13.6/4 within the stated approximate hydrogen model, not an experimental energy."),
    Case("hydrogen_negative_n", "quantum_energy_levels", ("hydrogen:-2",), "reject", {}, "Principal quantum numbers in this hydrogen model are positive integers."),
    Case("si_speed_of_light", "astropy_constants", ("c",), "fields", fields(**{r"Constant c:\s*([-+\d.eE]+)": (299792458., 50.)}), "SI defining speed of light, with the adapter's seven-significant-digit display tolerance."),
    Case("metric_unit_conversion", "astropy_unit_convert", ("1:km:m",), "fields", fields(**{r"=\s*([-+\d.eE]+)": (1000., .0005)}), "Exactly 1000 metres per kilometre."),
    Case("advertised_thermal_conversion", "astropy_unit_convert", ("5000:K:eV",), "fields", fields(**{r"=\s*([-+\d.eE]+)": (5000*1.380649e-23/1.602176634e-19, .0000005)}), "The adapter explicitly advertises K→eV; use thermal energy k_B T with exact SI k_B/e."),
    Case("blackbody_model", "astropy_blackbody", ("1000",), "blackbody", {}, "Planck peak equations and Stefan-Boltzmann law at synthetic 1000 K, including declared rounded Wien constants.", "Model consistency, not an observed star or a new physical result."),
    Case("cosmology_origin", "astropy_cosmology", ("luminosity_distance:0",), "fields", fields(**{r"\n\s+([-+\d.eE]+) Mpc": (0., .00005)}), "Luminosity distance at zero redshift is zero."),
    Case("cosmology_reciprocity", "astropy_cosmology", ("luminosity_distance:0.5", "angular_diameter_distance:0.5"), "reciprocity", {"z": .5}, "D_L=(1+z)² D_A for the same FLRW model and redshift.", "Metamorphic relation; does not independently validate all Planck18 parameters or integrals."),
    Case("small_prime_gap", "prime_gap_analysis", ("30",), "fields", fields(**{r"Number of primes:\s*([-+\d.eE]+)": (10., 0.), r"Mean gap:\s*([-+\d.eE]+)": (3., .00005), r"Max gap:\s*([-+\d.eE]+)": (6., 0.)}), "Independent trial division below 30 gives 10 primes and gaps summing to 27 with maximum 6."),
    Case("diamond_cell_count", "pymatgen_structure", ("Si",), "diamond", {"a": 5.431}, "A diamond conventional cube contains eight atoms; equivalent primitive cells have the same atoms/volume ratio.", "Crystallographic model consistency, not measured silicon density."),
    Case("h2_retained_numerical_certificate", "h2_rhf_certificate", ('{"distance_angstrom":"0.74"}',), "h2", {}, "Replay the independent NumPy audit of retained RHF/STO-3G evidence.", "Shared integrals; numerical consistency only, no discovery or rigorous physical-energy bound."),
    Case("ssh_rational_certificate", "ssh_gap_certificate", ('{"hoppings":["1","1","1"],"iterations":0}',), "ssh", {}, "Replay rational witness inequalities and check they contain the independent four-site analytic gap² 6−2√5.", "Finite supplied Hamiltonian only; known linear algebra."),
]

CORE_CASE_IDS = {case.id for case in CASES}
CASES.extend([
    Case("odd_cycle_chromatic", "graph_theory", ("chromatic:cycle:5",), "fields", fields(**{r"exact χ \(brute force, n≤12\):\s*([-+\d.eE]+)": (3., 0.)}), "An odd five-cycle needs three colors: alternating two colors fails and a third suffices."),
    Case("empty_graph_chromatic", "graph_theory", ("chromatic:complete:0",), "reject_or_fields", fields(**{r"exact χ \(brute force, n≤12\):\s*([-+\d.eE]+)": (0., 0.)}), "The empty graph has chromatic number zero; explicitly rejecting a nonempty-only domain is also acceptable."),
    Case("self_loop_chromatic", "graph_theory", ("chromatic:edges:1-1",), "reject", {}, "A self-loop forbids a proper coloring; reject unsupported loop graphs rather than claim finite chromatic number."),
    Case("cycle_eulerian", "graph_theory", ("eulerian:cycle:4",), "contains_all", {"texts": ["vertices with odd degree: 0", "verdict: has an Eulerian circuit"]}, "The four-cycle itself traverses every edge once and returns to its start."),
    Case("fibonacci_six", "sequence_analyzer", ("generate:fibonacci:6",), "contains", {"text": "First 6 terms: [1, 1, 2, 3, 5, 8]"}, "Six terms under the explicitly chosen F1=F2=1 recurrence."),
    Case("fibonacci_one", "sequence_analyzer", ("generate:fibonacci:1",), "contains", {"text": "First 1 terms: [1]"}, "Requesting one Fibonacci term must return one term, using the adapter's F1=1 convention."),
    Case("fibonacci_negative_count", "sequence_analyzer", ("generate:fibonacci:-1",), "reject", {}, "A requested negative number of terms must be rejected."),
    Case("sine_limit", "symbolic_calculus", ("limit:sin(x)/x:x->0",), "contains", {"text": "Result: 1"}, "The elementary limit of sin(x)/x at zero equals one."),
    Case("taylor_requested_degree", "symbolic_calculus", ("taylor:exp(x):x:0:2",), "contains_all", {"texts": ["Order: 2", "Series: x**2/2 + x + 1"]}, "The documented degree field must be honored; exp(x) through degree two has coefficients 1,1,1/2."),
    Case("tetrahedron_euler_value", "topology_invariants", ("euler_char:fv:4,6,4",), "fields", fields(**{r"result: χ =\s*([-+\d.eE]+)": (2., 0.)}), "The supplied tetrahedron-boundary counts give 4−6+4=2; no arbitrary-complex existence claim."),
    Case("tetrahedron_euler_trace", "topology_invariants", ("euler_char:fv:4,6,4",), "euler_trace", {"counts": [4, 6, 4], "chi": 2}, "The displayed arithmetic derivation must evaluate to its reported Euler characteristic, including all signs."),
    Case("negative_face_count", "topology_invariants", ("euler_char:fv:4,-6,4",), "reject", {}, "Cell counts must be nonnegative integers."),
    Case("goldbach_small_finite", "number_theory_advanced", ("goldbach:4-10",), "contains_all", {"texts": ["Even numbers tested: 4", "Verification rate: 4/4", "4 = 2 + 2", "10 = 3 + 7"]}, "Exhaustive decompositions of 4,6,8,10 into two primes; this finite check does not prove Goldbach's conjecture."),
    Case("goldbach_odd_start_count", "number_theory_advanced", ("goldbach:5-9",), "contains_all", {"texts": ["Even numbers tested: 2", "Verification rate: 2/2"]}, "There are exactly two even integers in [5,9]; denominator must match the tested set."),
])

INSPECTED_MODULES = {"app.run_agent_with_tools_legacy", "app.extended_science_tools"}
NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
DEPENDENCY = re.compile(r"(?:No module named|not available in this environment|not available\.|requires core\.atlas_real_tools|requires.*module|not installed)", re.I)


def rejection(output):
    return bool(re.search(r"(?:^|\n)\s*(?:Error\b|Invalid\b|Blocked\b)|(?:^|\n)[^\n:]{1,45}\bError:|correlation undefined|undefined correlation", output, re.I))


def numeric(output, pattern):
    match = re.search(pattern, output)
    if not match:
        raise ValueError(f"missing numeric field: {pattern}")
    value = float(match.group(1))
    if not math.isfinite(value):
        raise ValueError("non-finite numeric result")
    return value


def assess(case, outputs):
    """Evaluate retained outputs; no producer invocation or model grading."""
    checks = []

    def check(name, valid, **details):
        checks.append({"name": name, "passed": bool(valid), **details})

    try:
        if len(outputs) != len(case.inputs) or not all(isinstance(x, str) for x in outputs):
            raise ValueError("wrong output count/type")
        text = outputs[0]
        if case.oracle == "reject":
            check("explicit_invalid_input_status", rejection(text))
            if "reason_pattern" in case.expected:
                check("specific_rejection_reason", re.search(case.expected["reason_pattern"], text, re.I) is not None)
        elif case.oracle == "reject_or_fields" and rejection(text):
            check("unsupported_input_explicitly_rejected", True)
        else:
            check("no_operational_error", all(not rejection(x) for x in outputs))
            if case.oracle in {"fields", "reject_or_fields"}:
                for field in case.expected["fields"]:
                    value = numeric(text, field["pattern"])
                    check(field["pattern"], abs(value-field["value"]) <= field["atol"], observed=value, expected=field["value"], tolerance=field["atol"])
            elif case.oracle == "contains":
                check("required_result", case.expected["text"] in text)
            elif case.oracle == "contains_all":
                for value in case.expected["texts"]:
                    check(value, value in text)
            elif case.oracle == "repeat":
                check("seeded_byte_replay", len(set(outputs)) == 1)
                check("sample_result_header", "Sample from normal (n=8, seed=42)" in text)
                check("finite_sample_summary", re.search(r"\b(?:nan|inf)\b", text, re.I) is None)
                values = {key: numeric(text, key+r"\s*=\s*("+NUMBER+")") for key in ("mean", "std", "min", "max", "median")}
                check("sample_summary_invariants", values["std"] >= 0 and values["min"] <= values["mean"] <= values["max"] and values["min"] <= values["median"] <= values["max"])
            elif case.oracle == "reciprocity":
                dl, da = [numeric(x, r"\n\s+("+NUMBER+r") Mpc") for x in outputs]
                check("distance_reciprocity", abs(dl-(1+case.expected["z"])**2*da) <= .0003, residual=abs(dl-2.25*da), tolerance_mpc=.0003)
            elif case.oracle == "blackbody":
                h, k, c, temperature = 6.62607015e-34, 1.380649e-23, 299792458., 1000.
                # Solve x = n(1-exp(-x)) independently by scalar bisection.
                roots = []
                for n in (5, 3):
                    low, high = 1., float(n)
                    for _ in range(80):
                        middle = (low+high)/2
                        if middle-n*(1-math.exp(-middle)) > 0:
                            high = middle
                        else:
                            low = middle
                    roots.append((low+high)/2)
                expected = [h*c/(roots[0]*k*temperature)*1e9, roots[1]*k*temperature/h/1e12,
                            2*math.pi**5*k**4/(15*h**3*c*c)*temperature**4]
                patterns = [r"peak wavelength:\s*("+NUMBER+")", r"peak frequency:\s*("+NUMBER+")", r"emittance:\s*("+NUMBER+")"]
                for pattern, value, tolerance in zip(patterns, expected, (.25, .005, .5)):
                    observed = numeric(text, pattern)
                    check(pattern, abs(observed-value) <= tolerance, observed=observed, expected=value, tolerance=tolerance)
            elif case.oracle == "diamond":
                atoms = numeric(text, r"Number of sites:\s*("+NUMBER+")")
                volume = numeric(text, r"Volume:\s*("+NUMBER+")")
                expected = 8/case.expected["a"]**3
                check("diamond_atoms_per_volume", abs(atoms/volume-expected) <= .000001,
                      observed=atoms/volume, expected=expected, tolerance=.000001)
            elif case.oracle == "euler_trace":
                line = re.search(r"computation: χ = ([^\n]+)", text)
                if not line:
                    raise ValueError("missing displayed computation")
                terms = re.findall(r"([+-]?\d+)·\(-1\)\^(\d+)", line.group(1))
                check("all_terms_present", len(terms) == len(case.expected["counts"]))
                displayed = sum(int(coefficient)*(-1)**int(power) for coefficient, power in terms)
                check("displayed_derivation_matches_result", displayed == case.expected["chi"], observed=displayed, expected=case.expected["chi"])
            elif case.oracle == "h2":
                from atlas.app.h2_rhf_verifier import verify_h2_rhf_certificate
                certificate = json.loads(text)
                audit = verify_h2_rhf_certificate(certificate)
                check("retained_h2_audit", audit["valid"], failures=audit["failures"])
                check("input_binding", certificate["input"] == {"distance_angstrom": "37/50"})
            elif case.oracle == "ssh":
                from atlas.app.ssh_certificate_tool import decode_gap_certificate
                from atlas.app.ssh_spectral_certificate import verify_gap_certificate
                certificate = decode_gap_certificate(json.loads(text)["certificate"])
                check("exact_witness_replay", verify_gap_certificate(certificate))
                exact_model = 6-2*math.sqrt(5)
                check("independent_four_site_gap", float(certificate["gap_squared_lower"]) <= exact_model <= float(certificate["gap_squared_upper"]))
            else:
                raise ValueError("unknown oracle")
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError) as exc:
        check("parse_and_oracle", False, error=str(exc))
    return {"passed": bool(checks) and all(x["passed"] for x in checks), "checks": checks,
            "scientific_discovery": False, "scope": case.scope}


@contextmanager
def offline_guard(attempts):
    """Block outbound sockets, DNS and spawned programs during source-inspected probes."""
    originals = [(socket.socket, "connect"), (socket.socket, "connect_ex"),
                 (socket.socket, "sendto"), (socket, "create_connection"),
                 (socket, "getaddrinfo"), (subprocess, "Popen")]
    saved = [(owner, name, getattr(owner, name)) for owner, name in originals]

    def blocked_function(operation):
        def blocked(*args, **kwargs):
            # Retain code locations only, never socket addresses, arguments,
            # environment values or local variables that could include secrets.
            frames = traceback.extract_stack(limit=9)[:-1]
            attempts.append({"kind": operation, "call_sites": [
                {"file": frame.filename, "line": frame.lineno, "function": frame.name}
                for frame in frames]})
            raise RuntimeError("offline contract audit forbids network or subprocess operations")
        return blocked

    for owner, name, _ in saved:
        setattr(owner, name, blocked_function(f"{owner.__name__}.{name}"))
    try:
        yield
    finally:
        for owner, name, value in saved:
            setattr(owner, name, value)


@contextmanager
def deadline(seconds):
    old = signal.getsignal(signal.SIGALRM)

    def expired(signum, frame):
        raise TimeoutError("bounded local probe exceeded deadline")

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


FIXTURES = {
    "astronomy": ("Synthetic redshifts [0,0.1,0.5] or blackbody T=1000 K", "Zero-distance boundary, units and distance/temperature scaling within a declared model"),
    "biology": ("Synthetic nonfunctional DNA ACGTAC or peptide AG", "Symbol counts, reverse complement, declared mass convention; no inferred biological function"),
    "chemistry": ("Water H2O or two H atoms at explicit distance; no synthesis", "Stoichiometry/units or a retained numerical energy audit; no chemical-accuracy claim"),
    "physics": ("Synthetic hydrogen n=1,2 or SI unit conversion", "Dimensional consistency and closed-form model controls"),
    "mathematics": ("Polynomial x²−4 or graph cycle:4, at most 10 vertices", "Exact substitution, small exhaustive enumeration or known finite identity"),
    "number_theory": ("Integers below 30; any optional series capped at 1000", "Independent trial division and exact counts; no asymptotic claim"),
    "statistics": ("Synthetic arrays [1,2,3,4] and [2,4,6,8]", "Hand-computed moments/affine correlation with explicit undefined cases"),
    "materials_science": ("Ideal synthetic Si diamond cell; no material production", "Atom counts, determinant cell volume and stoichiometry under an explicit lattice"),
    "materials": ("Ideal synthetic Si diamond cell; no material production", "Atom counts, lattice volume and stoichiometry; prediction accuracy remains unverified"),
    "climate": ("Synthetic annual series t=0..4 and y=2t+3", "Slope 2 with supplied time spacing, units and no observational inference"),
    "research": ("Offline fixture containing two public DOI strings and one duplicate", "Exact de-duplication/provenance only; actual literature networking is excluded"),
    "engineering": ("Synthetic load/displacement arrays and a unit cube; no device commands", "Dimensions, conservation and known linear solution after operation schema is reviewed"),
}


def proposal(descriptor):
    name, domain = descriptor["name"], descriptor["domain"]
    fixture, oracle = FIXTURES.get(domain, (
        "Small wholly synthetic array/phantom with explicit units; no patient data, equipment or external actions",
        "Shape, units, declared invariants and a separately specified analytic baseline before execution"))
    dynamic = [case for case in CASES if case.tool == name]
    if dynamic:
        return {"status": "unexecuted", "safe_fixture": fixture, "cases": [asdict(case) for case in dynamic],
                "expected_oracle": oracle, "cost": "At most 15 seconds per inspected local case; no external services", "risks": ["Numerical/model assumptions and output parsing; case success is not general certification"]}
    routed = name.startswith(("service_", "evidence_corroborate_"))
    network = domain == "research" or name in {"julia_computation", "dnabert2_analysis", "dnabert2_batch_analysis"}
    return {"status": "needscontract" if routed or not network else "unexecuted",
            "safe_fixture": fixture, "cases": [], "candidate_input": None,
            "input_contract_pending": descriptor.get("input_format", ""),
            "expected_oracle": oracle,
            "cost": "Unknown until dispatcher/dependency inspection; no execution authorized by this audit",
            "risks": ["Service/operation/side-effect schema not inspected; do not execute" if routed else "No approved bounded invocation and independent output oracle yet", "Network, model, patient-data and external-action routes are excluded"],
            "reason": "A safe data fixture is specified, but executable syntax/oracle is deliberately not invented from metadata."}


def selected_cases(wave):
    if wave not in {"all", "core", "boundaries"}:
        raise ValueError("unknown audit wave")
    return [case for case in CASES if wave == "all" or (case.id in CORE_CASE_IDS) == (wave == "core")]


def execute(output, wave="all"):
    from core.execution_evidence import EvidenceRun, evidence_span, verify_run
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    sources = [Path(__file__).resolve(), ROOT/"core/execution_evidence.py", ROOT/"core/atlas_worker.py",
               ROOT/"atlas/app/run_agent_with_tools_legacy.py", ROOT/"atlas/app/extended_science_tools.py",
               ROOT/"core/atlas_real_tools.py", ROOT/"atlas/app/h2_rhf_verifier.py", ROOT/"atlas/app/ssh_spectral_certificate.py"]
    run = EvidenceRun(output/"evidence", metadata={"kind": "operator_selected_contract_QA", "no_models": True, "no_discovery_claim": True}, source_paths=sources)
    attempts = []
    results = []
    with run.activate(), offline_guard(attempts):
        # Import redirects stdout during startup; AtlasWorker restores it.
        from core.atlas_worker import AtlasWorker
        worker = AtlasWorker()
        descriptors = worker.describe_tools()
        run.event("inventory.described", {"tools": descriptors})
        inventory = []
        for descriptor in descriptors:
            item = dict(descriptor)
            tool = worker.registry.get_tool(item["name"])
            item["descriptor_evidence_grade"] = tool.evidence_grade
            item["coverage"] = proposal(descriptor)
            inventory.append(item)
        for case in selected_cases(wave):
            descriptor = worker.registry.get_tool(case.tool)
            if case.tool == "h2_rhf_certificate":
                # The retained run-01 found its lazy import needs a subprocess.
                # H2 was already audited via the native chain; do not report a
                # restriction of this narrower QA profile as a chemical bug.
                reason = "tool_not_run: H2 import requires a subprocess capability excluded by this offline profile; see run-01 guard rejection"
                run.event("contract.skipped", {"case": asdict(case), "reason": reason}, actor="audit.operator")
                results.append({"case": asdict(case), "status": "unexecuted", "outputs": [], "reason": reason})
                continue
            if descriptor is None or descriptor.function.__module__ not in INSPECTED_MODULES:
                results.append({"case": asdict(case), "status": "unexecuted", "reason": "Missing or uninspected callback"})
                continue
            observed = []
            started = time.monotonic()
            execution_error = None
            with evidence_span("contract.case", asdict(case), actor="audit.operator") as case_span:
                attempts_before = len(attempts)
                try:
                    for value in case.inputs:
                        with evidence_span("atlas.local_probe", {"tool_name": case.tool, "tool_input": value}, actor="audit.operator") as probe:
                            with deadline(case.timeout_seconds):
                                result = worker.run_tool(case.tool, value)
                            observed.append(result)
                            probe.result(result)
                except Exception as exc:
                    execution_error = f"{type(exc).__name__}: {exc}"
                verdict = assess(case, observed)
                status = "verifiedcase" if verdict["passed"] else "failure"
                if any(DEPENDENCY.search(value) for value in observed):
                    status = "dependency"
                if len(attempts) > attempts_before:
                    status = "unexecuted"
                row = {"case": asdict(case), "status": status, "outputs": observed,
                       "verdict": verdict, "execution_error": execution_error,
                       "elapsed_seconds": time.monotonic()-started,
                       "callable_module": descriptor.function.__module__,
                       "callable_source": inspect.getsourcefile(descriptor.function)}
                case_span.result(row)
                results.append(row)
    for item in inventory:
        tests = [result for result in results if result["case"]["tool"] == item["name"]]
        if tests:
            statuses = {result["status"] for result in tests}
            item["coverage"]["status"] = ("failure" if "failure" in statuses else "dependency" if "dependency" in statuses else "verifiedcase" if statuses == {"verifiedcase"} else "unexecuted")
            item["coverage"]["executed_case_ids"] = [row["case"]["id"] for row in tests]
    seal = run.seal()
    verification = verify_run(run.path, expected_root=seal["root_sha256"])
    summary = {"schema": "amy.tool_contract_coverage.v1", "timestamp_utc": datetime.now(timezone.utc).isoformat(),
               "kind": "operator_selected_QA_not_native_scientific_discovery",
               "selected_wave": wave,
               "tool_count": len(inventory), "domain_count": len({item["domain"] for item in inventory}),
               "case_count": len(results), "actual_tool_calls": sum(len(row.get("outputs", [])) for row in results),
               "case_status_counts": {key: sum(row["status"] == key for row in results) for key in ("verifiedcase", "failure", "needscontract", "dependency", "unexecuted")},
               "tool_status_counts": {key: sum(item["coverage"]["status"] == key for item in inventory) for key in ("verifiedcase", "failure", "needscontract", "dependency", "unexecuted")},
               "executed_domains": sorted({item["domain"] for item in inventory if item["coverage"]["status"] in {"verifiedcase", "failure", "dependency"}}),
               "blocked_operation_attempts": attempts, "evidence_root": seal["root_sha256"],
               "execution_integrity": verification, "model_calls": 0,
               "limitations": ["One verified case does not certify the whole tool or a scientific theory.", "Uninspected routes were not executed; candidate fixtures do not imply a valid API call.", "This is operator-selected QA, not autonomous AMY research or discovery.", "The network/process guard is in-process defensive control, not an operating-system sandbox."]}
    for name, data in (("inventory.json", inventory), ("cases.json", results), ("summary.json", summary), ("verification.json", verification)):
        (output/name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
    (output/"source-sha256.json").write_text(json.dumps({str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if verification["integrity_verified"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Fresh directory; never overwrite an earlier audit")
    parser.add_argument("--wave", choices=("all", "core", "boundaries"), default="all", help="Execute only a source-inspected case set; per-run inventory does not inherit prior successes")
    args = parser.parse_args()
    return execute(args.output, args.wave)


if __name__ == "__main__":
    raise SystemExit(main())
