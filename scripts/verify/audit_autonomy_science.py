"""Fixed offline oracles for the six-tool autonomous science protocol.

No service producer, solver, network or model is called here. The three
certificate tools use the existing independent domain replay. Other results
are finite model calculations, never provider-authenticated physical truth.
"""
from __future__ import annotations

import json
import math

CERTIFICATES = {"h2_rhf_certificate", "ssh_gap_certificate", "population_selection_certificate"}
SERVICES = {"service_plasmaphysicsservice", "service_gravitationallensingservice", "service_quantumphysicsservice"}
MILLENNIUM_TOOLS = {
    "riemann_zeta_certificate",
    "bsd_elliptic_certificate",
    "p_vs_np_complexity_certificate",
    "yang_mills_lattice_certificate",
    "hodge_variety_certificate",
}
FORMAL_TOOLS = {"lean4_prove_certificate"}
QUANTUM_ABSOLUTE_TOLERANCE = 1e-5


def _json(value, cap):
    raw = value if isinstance(value, str) else json.dumps(value, allow_nan=False)
    if len(raw.encode("utf-8")) > cap:
        raise ValueError("JSON byte cap exceeded")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    result = json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
    json.dumps(result, allow_nan=False)
    if not isinstance(result, dict):
        raise ValueError("JSON object required")
    return result


def _number(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(label + " must be finite numeric")
    return value


def _fields(data, allowed):
    if set(data)-set(allowed):
        raise ValueError("unsupported input field")


def audit_scientific_result(tool_name, tool_input, raw_output):
    report = {"eligible": False, "not_evaluated": True, "passed": None, "status": "not_evaluated",
              "errors": [], "checks": [], "scope": "", "summary": {}, "unchecked_fields": [],
              "physical_truth_verified": False, "novelty_verified": False, "provider_authenticated": False}
    if tool_name not in CERTIFICATES | SERVICES | MILLENNIUM_TOOLS | FORMAL_TOOLS:
        report["errors"] = ["tool outside audit scope"]
        return report

    if tool_name in FORMAL_TOOLS:
        try:
            from core.scientific_certificate_checks import check_scientific_certificate
            chk = check_scientific_certificate(tool_name, raw_output, expected_input=tool_input)
            if chk and chk.get("verification_status") == "unsupported_legacy_certificate":
                report.update(
                    eligible=True,
                    not_evaluated=True,
                    passed=False,
                    status="unsupported_legacy_certificate",
                    scope=chk.get("scope", "Legacy observation; independent request-bound verification unavailable"),
                    errors=chk.get("errors", []),
                )
                return report
            report.update(eligible=True, not_evaluated=False)
            passed = bool(chk and chk.get("valid"))
            report.update(
                passed=passed,
                status="passed" if passed else "failed",
                summary=chk.get("summary", {}) if chk else {},
                scope=chk.get("scope", "Lean 4 kernel formal theorem verification") if chk else "Lean 4 verification",
                errors=chk.get("errors", []) if (chk and not passed) else []
            )
        except Exception as exc:
            report.update(eligible=True, not_evaluated=False, passed=False, status="failed", errors=[f"formal verification error: {exc}"])
        return report

    if tool_name in MILLENNIUM_TOOLS:
        # Preserve the observation separately; legacy producer flags and broad
        # sanity checks cannot certify its truth or bind it to this request.
        report.update(eligible=True, not_evaluated=True, passed=False,
                      status="unsupported_legacy_certificate",
                      scope="Legacy observation; independent request-bound verification unavailable",
                      errors=["Independent request-bound verifier required; producer flags are not evidence"])
        return report
    if tool_name in CERTIFICATES:
        report.update(eligible=True, not_evaluated=False)
        try:
            from scripts.verify.verify_native_science_run import independent_domain_check
            check = independent_domain_check(tool_name, raw_output, tool_input)
            passed = all(check[k] is True for k in ("model_instance_valid", "input_bound", "envelope_valid"))
            report.update(passed=passed, status="passed" if passed else "failed", summary=check["summary"],
                          scope=check["certificate_kind"])
            if not passed:
                report["errors"].append("domain verification, exact request binding or envelope failed")
        except Exception as exc:
            report.update(passed=False, status="failed", errors=[type(exc).__name__ + ": " + str(exc)])
        return report

    try:
        request = _json(tool_input, 8192)
        expected = {}
        if tool_name == "service_plasmaphysicsservice":
            _fields(request, {"operation", "temperature", "density", "magnetic_field"})
            if request.get("operation") != "calculate_parameters":
                raise ValueError("plasma operation outside audit")
            t, n, b = (_number(request.get(k, d), k) for k, d in (("temperature", 1e6), ("density", 1e20), ("magnetic_field", 1)))
            if t <= 0 or n <= 0 or b == 0:
                raise ValueError("plasma input outside positive finite thermal-scale model")
            k, e, m, eps = 1.381e-23, 1.602e-19, 9.109e-31, 8.854e-12
            expected = {"debye_length": math.sqrt(eps*k*t/n)/e, "plasma_frequency": e*math.sqrt(n/(eps*m)),
                        "larmor_radius": math.sqrt(k*t*m)/(e*abs(b)), "cyclotron_frequency": e*b/m}
            report["scope"] = "Four classical plasma scales with declared rounded constants; no stability or empirical claim."
        elif tool_name == "service_gravitationallensingservice":
            _fields(request, {"action", "lens_mass_solar", "source_distance_kpc", "lens_distance_kpc", "impact_parameter_au", "relative_velocity_km_s"})
            if request.get("action") != "analyze_microlensing":
                raise ValueError("lensing action outside audit")
            mass, ds, dl, impact, speed = (_number(request[k], k) for k in (
                "lens_mass_solar", "source_distance_kpc", "lens_distance_kpc", "impact_parameter_au", "relative_velocity_km_s"))
            if min(mass, ds, dl, impact, speed) <= 0 or ds <= dl:
                raise ValueError("lensing input outside positive point-lens geometry")
            ds *= 1000*3.086e16; dl *= 1000*3.086e16
            radius = math.sqrt(4*6.674e-11*(mass*1.989e30)*dl*(ds-dl)/(2.998e8**2*ds))/1.496e11
            u = impact/radius
            crossing = radius*1.496e8/speed/86400
            expected = {"einstein_radius_au": radius, "impact_parameter_normalized": u,
                        "maximum_magnification": (u*u+2)/math.sqrt(u*u*(u*u+4)),
                        "einstein_crossing_time_days": crossing, "event_duration_days": 2*crossing}
            report["scope"] = "Point mass, point source, rectilinear microlensing; radius, crossing time and full sampled light curve."
            report["unchecked_fields"] = ["event_classification", "observational_predictions"]
        else:
            _fields(request, {"operation", "parameters"})
            operation = request.get("operation")
            if operation not in {"simulate_spin_evolution", "simulate_two_level_system"}:
                raise ValueError("quantum operation outside audit")
            params = request.get("parameters", {})
            if not isinstance(params, dict):
                raise ValueError("quantum parameters must be object")
            _fields(params, {"Bx", "By", "Bz", "t_max", "n_points"} if operation == "simulate_spin_evolution" else {"omega", "gamma", "t_max", "n_points"})
            count, end = params.get("n_points", 100 if operation == "simulate_spin_evolution" else 250), _number(params.get("t_max", 10 if operation == "simulate_spin_evolution" else 25), "t_max")
            if type(count) is not int or not 2 <= count <= 101 or not 0 < end <= 10:
                raise ValueError("quantum grid outside predeclared 2..101 points, 0<t_max<=10")
            times = [end*i/(count-1) for i in range(count)]
            if operation == "simulate_spin_evolution":
                bx, by, bz = (_number(params.get(k, d), k) for k, d in (("Bx", 1), ("By", 0), ("Bz", 1)))
                magnitude = math.sqrt(bx*bx+by*by+bz*bz)
                expected = {"sx": [], "sy": [], "sz": []}
                for t in times:
                    if magnitude == 0:
                        x, y, z = 0., 0., 1.
                    else:
                        nx, ny, nz = bx/magnitude, by/magnitude, bz/magnitude
                        c, s = math.cos(magnitude*t), math.sin(magnitude*t)
                        x, y, z = ny*s+nx*nz*(1-c), -nx*s+ny*nz*(1-c), c+nz*nz*(1-c)
                    for key, value in zip(("sx", "sy", "sz"), (x, y, z)):
                        expected[key].append(value)
                report["scope"] = "Constant-field H=B.sigma/2, hbar=1, initial |0>; Rodrigues rotation at the supplied times."
            else:
                omega, gamma = _number(params.get("omega", 1), "omega"), _number(params.get("gamma", .1), "gamma")
                if omega <= 0 or gamma < 0:
                    raise ValueError("two-level requires omega>0 and gamma>=0")
                excited = [math.exp(-gamma*t) for t in times]
                expected = {"population_excited": excited, "population_ground": [1-x for x in excited], "sz": [2*x-1 for x in excited]}
                report["scope"] = "H=+omega*sigma_z/2, hbar=1, initial excited |0>, amplitude damping; finite sampled trajectory."
    except (ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as exc:
        report["errors"].append(str(exc))
        return report

    report.update(eligible=True, not_evaluated=False)
    def near(label, actual, target, atol=1e-9, rtol=1e-9):
        actual = _number(actual, label)
        target = _number(target, label + " oracle target")
        passed = abs(actual-target) <= atol+rtol*abs(target)
        report["checks"].append({"quantity": label, "observed": actual, "expected": target,
                                 "atol": atol, "rtol": rtol, "passed": passed})
        if not passed:
            report["errors"].append(label + " differs from independent oracle")
    def series(label, values, targets, atol=1e-9, rtol=1e-9):
        if not isinstance(values, list) or len(values) != len(targets):
            raise ValueError(label + " length differs from declared full grid")
        for i, target in enumerate(targets):
            near(f"{label}[{i}]", values[i], target, atol, rtol)
    try:
        data = _json(raw_output, 1024*1024)
        if tool_name == "service_plasmaphysicsservice":
            legacy_keys = set(expected)
            unit_keys = legacy_keys | {"plasma_frequency_hz", "cyclotron_frequency_hz",
                                       "units", "cyclotron_frequency_convention"}
            if set(data) == legacy_keys:
                report["output_schema"] = "plasma.scales.legacy.v1"
                report["scope"] = "Four classical plasma scales with implicit angular frequencies in rad/s; rounded constants, no explicit unit metadata or empirical claim."
            elif set(data) == unit_keys:
                report["output_schema"] = "plasma.scales.units.v2"
                expected.update(plasma_frequency_hz=expected["plasma_frequency"]/(2*math.pi),
                                cyclotron_frequency_hz=expected["cyclotron_frequency"]/(2*math.pi))
                units = {"debye_length": "m", "larmor_radius": "m",
                         "plasma_frequency": "rad/s", "cyclotron_frequency": "rad/s",
                         "plasma_frequency_hz": "Hz", "cyclotron_frequency_hz": "Hz"}
                if data["units"] != units:
                    raise ValueError("plasma unit metadata differs")
                if data["cyclotron_frequency_convention"] != "positive_e_times_signed_B_over_m_e":
                    raise ValueError("plasma signed scalar field convention differs")
                report["scope"] = "Six classical plasma scales, explicit rad/s and Hz units and signed positive-e field convention; rounded constants, no MHD stability or empirical claim."
            else:
                raise ValueError("plasma output keys differ")
            for key, target in expected.items():
                if report["output_schema"] == "plasma.scales.units.v2":
                    near(key, data[key], target, atol=0, rtol=1e-12)
                else:
                    near(key, data[key], target, 1e-15 if "length" in key or "radius" in key else 1e-4)
            report["summary"] = dict(data)
        elif tool_name == "service_gravitationallensingservice":
            parameters = data["microlensing_parameters"]
            for key, target in expected.items():
                near(key, parameters[key], target)
            target_times = [-4*crossing+8*crossing*i/199 for i in range(200)]
            curve = data["light_curve"]
            series("time_days", curve["time_days"], target_times)
            magnifications = []
            for t in target_times:
                z = u*u+(t/crossing)**2
                magnifications.append((z+2)/math.sqrt(z*(z+4)))
            series("magnification", curve["magnification"], magnifications)
            series("flux_normalized", curve["flux_normalized"], magnifications)
            report["summary"] = {key: parameters[key] for key in expected}
        else:
            if data["simulation_type"] != ("spin_evolution" if operation == "simulate_spin_evolution" else "two_level_system"):
                raise ValueError("quantum simulation type mismatch")
            declared = data["parameters"]
            if declared["time_range"] != {"t_min": 0, "t_max": end, "n_points": count}:
                raise ValueError("quantum declared time grid differs from input")
            if operation == "simulate_spin_evolution":
                actual_field = declared["magnetic_field"]
                if any(_number(actual_field[k], k) != v for k, v in zip(("Bx", "By", "Bz"), (bx, by, bz))):
                    raise ValueError("quantum declared magnetic field differs from input")
            elif _number(declared["omega"], "omega") != omega or _number(declared["gamma"], "gamma") != gamma:
                raise ValueError("quantum declared rates differ from input")
            series("time", data["results"]["time"], times, 1e-12, 1e-12)
            for key, target in expected.items():
                series(key, data["results"]["expectation_values"][key], target, QUANTUM_ABSOLUTE_TOLERANCE, 0)
            report["summary"] = {"sample_count": count, "t_max": end,
                                 "final_values": {key: data["results"]["expectation_values"][key][-1] for key in expected}}
        report.update(passed=not report["errors"], status="failed" if report["errors"] else "passed")
    except (ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
        report.update(passed=False, status="failed")
        report["errors"].append(str(exc))
    return report
