"""Additional source-inspected local controls, without model or network calls."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.diagnostics.audit_tool_contracts import Case, assess, fields, offline_guard, deadline, numeric, NUMBER
from core.execution_evidence import EvidenceRun, evidence_span, verify_run

CASES = [
    Case("ttest_equal_nonconstant_samples", "hypothesis_tester", ("ttest:[1,2,3]:[1,2,3]",), "fields", fields(**{r"t-statistic=([-+\d.eE]+)":(0.,.00005),r"p-value=([-+\d.eE]+)":(1.,.00005)}), "Identical nonconstant samples have t=0 and a two-sided p-value of 1."),
    Case("pearson_constant_test", "hypothesis_tester", ("pearson:[1,1,1]:[2,3,4]",), "reject", {}, "Pearson's coefficient is undefined when a sample has zero variance; require explicit rejection rather than NaN as a result."),
    Case("ttest_constant_equal_samples", "hypothesis_tester", ("ttest:[1,1,1]:[1,1,1]",), "reject", {}, "The t statistic is 0/0 for identical constant samples; the undefined test must be explicit."),
    Case("shapiro_below_minimum_sample", "hypothesis_tester", ("shapiro:[1,2]",), "reject", {}, "The Shapiro-Wilk test requires at least three observations; require explicit rejection."),
    Case("effect_unit_mean_shift", "two_sample_effect_power", ("[1,2,3]:[2,3,4]",), "fields", fields(**{r"mean_difference\(group2-group1\)=([-+\d.eE]+)":(1.,.0000005),r"Cohen's d=([-+\d.eE]+)":(1.,.0000005),r"Hedges g=([-+\d.eE]+)":(.8,.0000005)}), "Difference=1 and both sample standard deviations=1 give d=1; the declared small-sample correction gives g=4/5.", "Only stated descriptive effect fields are checked; not prospective power or inferential validity of the whole report."),
    Case("effect_zero_variance_different_means", "two_sample_effect_power", ("[1,1,1]:[2,2,2]",), "reject", {}, "Pooled SD zero and a nonzero mean difference make the standardized effect undefined; do not substitute d=0."),
    Case("grover_four_states", "quantum_circuit", ("grover:2",), "fields", fields(**{r"Success probability:\s*([-+\d.eE]+)":(1.,.00005)}), "For one marked state among four, one Grover iteration rotates pi/6 to pi/2; success probability is 1.", "Analytic formula control, not a quantum device execution or gate-count verification."),
    Case("qft_one_qubit_gate_count", "quantum_circuit", ("qft:1",), "fields", fields(**{r"Total gates:\s*([-+\d.eE]+)":(1.,0.)}), "A one-qubit QFT consists of one Hadamard; there are no controlled rotations or register-reversal swaps."),
    Case("qft_negative_qubits", "quantum_circuit", ("qft:-1",), "reject", {}, "A negative number of qubits is outside the circuit domain."),
    Case("bell_wrong_qubit_count", "quantum_circuit", ("bell:3",), "contains", {"text":"Bell state requires 2 qubits"}, "The explicit Bell-pair adapter must indicate that three qubits are outside its supported input."),
    Case("two_site_huckel_gap", "molecular_orbital_energy", ("2",), "fields", fields(**{r"HOMO-LUMO gap:\s*([-+\d.eE]+)":(5.,.0005)}), "The 2x2 matrix with diagonal -6 and off-diagonal -2.5 has eigenvalues -8.5 and -3.5 eV.", "Only this model gap is checked, not the reported delocalization-energy convention."),
    Case("zero_site_huckel", "molecular_orbital_energy", ("0",), "reject", {}, "An empty molecular basis has no defined HOMO-LUMO pair."),
    Case("rydberg_inverse_square_control", "rydberg_scaling_comparison", ("1,2,3,4;delta=0",), "fields", fields(**{r"inverse_square fit E = ([-+\d.eE]+)":(-13.6,.0000005)}), "E_n=-13.6/n² is exactly a line of slope -13.6 against 1/n² within display precision.", "Synthetic analytic control; no experimental validation of the Rydberg constant."),
    Case("rydberg_invalid_quantum_number", "rydberg_scaling_comparison", ("0,1,2,3",), "reject", {}, "Principal quantum numbers must be positive."),
    Case("rydberg_nonfinite_defect", "rydberg_scaling_comparison", ("1,2,3,4;delta=nan",), "reject", {}, "A non-finite perturbation parameter cannot support a finite residual-model comparison."),
    Case("cosmology_nonpositive_redshift", "cosmology_residual_comparison", ("0,1,2",), "reject", {}, "This tool explicitly restricts its residual comparison to positive redshifts."),
    Case("cosmology_declared_curvature", "cosmology_residual_comparison", ("0.1,1,2",), "curved_flrw", {}, "Luminosity distances must include transverse curvature for the tool's declared H0=67.660, Om0=.3097, Ode0=.6888 and Ok0=.0015.", "Internal Lambda-CDM model consistency against Astropy; does not compare with observational cosmology or certify the Planck18 label."),
]


def evaluate(case, outputs):
    if case.id == "bell_wrong_qubit_count":
        # Both the earlier plain diagnostic and the new explicit Error prefix
        # are legitimate rejection messages, not successful Bell calculations.
        valid = len(outputs) == 1 and "Bell state requires 2 qubits" in outputs[0] and "Fidelity:" not in outputs[0]
        return {"passed":valid,"checks":[{"name":"explicit_unsupported_bell_count","passed":valid}],
                "scope":case.scope,"scientific_discovery":False}
    if case.oracle != "curved_flrw":
        return assess(case, outputs)
    checks = []
    try:
        from astropy.cosmology import LambdaCDM
        cosmo = LambdaCDM(H0=67.660, Om0=.3097, Ode0=.6888, Tcmb0=0)
        if len(outputs) != 1:
            raise ValueError("expected one retained output")
        for z in (.1, 1., 2.):
            observed = numeric(outputs[0], rf"z={z:.6f}: (?:Planck18|model)_luminosity_distance_Mpc=({NUMBER})")
            expected = float(cosmo.luminosity_distance(z).value)
            checks.append({"name":f"luminosity_distance_z_{z}", "passed":abs(observed-expected) <= .000005,
                           "observed_Mpc":observed,"expected_Mpc":expected,"tolerance_Mpc":.000005})
    except Exception as exc:
        checks.append({"name":"oracle_evaluation", "passed":False, "error":f"{type(exc).__name__}: {exc}"})
    return {"passed":bool(checks) and all(c["passed"] for c in checks), "checks":checks,
            "scope":case.scope,"scientific_discovery":False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    sources = [Path(__file__).resolve(), ROOT/"scripts/diagnostics/audit_tool_contracts.py",
               ROOT/"core/execution_evidence.py",ROOT/"core/atlas_worker.py",ROOT/"core/atlas_real_tools.py",
               ROOT/"atlas/app/run_agent_with_tools_legacy.py",ROOT/"atlas/app/extended_science_tools.py"]
    run = EvidenceRun(output/"evidence", metadata={"kind":"operator_selected_contract_QA", "no_models":True,
         "native_AMY_research":False, "scientific_discovery":False}, source_paths=sources)
    attempts, results = [], []
    with run.activate(), offline_guard(attempts):
        from core.atlas_worker import AtlasWorker
        worker = AtlasWorker()
        run.event("inventory.described", {"tools":worker.describe_tools()})
        for case in CASES:
            descriptor = worker.registry.get_tool(case.tool)
            observed, error = [], None
            started, before = time.monotonic(), len(attempts)
            with evidence_span("contract.case",asdict(case),actor="audit.operator") as span:
                try:
                    if descriptor is None or descriptor.function.__module__ != "app.run_agent_with_tools_legacy":
                        raise ValueError("uninspected callback")
                    for value in case.inputs:
                        with evidence_span("atlas.local_probe",{"tool_name":case.tool,"tool_input":value},actor="audit.operator") as probe:
                            with deadline(case.timeout_seconds):
                                result = worker.run_tool(case.tool,value)
                            observed.append(result)
                            probe.result(result)
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                verdict = evaluate(case,observed)
                status = "unexecuted" if len(attempts)>before else "verifiedcase" if verdict["passed"] else "failure"
                row = {"case":asdict(case),"status":status,"outputs":observed,"verdict":verdict,
                       "execution_error":error,"elapsed_seconds":time.monotonic()-started}
                span.result(row)
                results.append(row)
    seal = run.seal()
    summary = {"case_count":len(results),"tool_count":len({c.tool for c in CASES}),
               "case_status_counts":{s:sum(r["status"]==s for r in results) for s in ("verifiedcase","failure","unexecuted")},
               "model_calls":0,"native_AMY_research":False,"blocked_operations":attempts,
               "evidence_root":seal["root_sha256"],"integrity":verify_run(run.path,expected_root=seal["root_sha256"])}
    for name,data in (("cases.json",results),("summary.json",summary)):
        (output/name).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k != "blocked_operations"}))

if __name__ == "__main__":
    main()
