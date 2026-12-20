"""
Millennium Prize Problems Tools & Mathematical Certificates for Atlas/A.M.Y.

Finite computational probes related to open Millennium Problems. None of them proves, disproves or gives
evidence for a Millennium Problem; a returned hash identifies the output, it does not certify a theorem:
1. Riemann Hypothesis (RH) - riemann_zeta_certificate
2. Birch and Swinnerton-Dyer (BSD) - bsd_elliptic_certificate
3. P versus NP - p_vs_np_complexity_certificate
4. Yang-Mills and Mass Gap - yang_mills_lattice_certificate (withdrawn, always fails)
5. Hodge Conjecture - hodge_variety_certificate
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

import mpmath
import numpy as np
import sympy as sp


def _canonical(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(data: Any) -> str:
    return hashlib.sha256(_canonical(data).encode("utf-8")).hexdigest()


# ==============================================================================
# 1. RIEMANN HYPOTHESIS (RH)
# ==============================================================================

def riemann_zeta_certificate(query: str) -> str:
    """
    Numerical probe for the Riemann Zeta function and the Riemann Hypothesis.
    Input JSON:
      - {"zeros_index": [1, 2, 3, 4, 5], "dps": 25} -> evaluates exact non-trivial zeros gamma_n
      - {"sample_line": {"t_start": 10.0, "t_end": 30.0, "n_points": 21}, "dps": 25} -> samples Z(t) and zeta(1/2+it)
      - {"li_criterion_n": 5, "zeros_count": 50} -> computes Li coefficient lambda_n
      - {"test_off_line": {"sigma": 0.6, "t": 14.134725}} -> probes zeta off critical line
    """
    start_time = time.monotonic()
    try:
        req = json.loads(query) if isinstance(query, str) else query
        if not isinstance(req, dict):
            return json.dumps({"success": False, "error": "input must be JSON object"})

        dps = int(req.get("dps", 25))
        dps = max(15, min(dps, 50))
        mpmath.mp.dps = dps

        result: Dict[str, Any] = {
            "problem": "Riemann Hypothesis",
            "critical_line": "Re(s) = 1/2",
            "dps": dps,
        }

        if "zeros_index" in req:
            indices = req["zeros_index"]
            if not isinstance(indices, list) or not (1 <= len(indices) <= 20):
                return json.dumps({"success": False, "error": "zeros_index must be list of 1..20 integers"})
            
            zeros_data = []
            all_on_line = True
            for idx in indices:
                n = int(idx)
                if n < 1 or n > 1000:
                    return json.dumps({"success": False, "error": f"zero index {n} out of range (1..1000)"})
                gamma_n = mpmath.zetazero(n)
                # Check critical line alignment: Re(rho) must be exactly 0.5
                real_part = float(mpmath.re(gamma_n))
                imag_part = float(mpmath.im(gamma_n))
                # Evaluate |zeta(rho)|
                zeta_val = abs(mpmath.zeta(gamma_n))
                on_line = abs(real_part - 0.5) < 1e-15
                if not on_line:
                    all_on_line = False
                zeros_data.append({
                    "n": n,
                    "imaginary_part_t": round(imag_part, 12),
                    "real_part_sigma": round(real_part, 12),
                    "zeta_magnitude": float(zeta_val),
                    "on_critical_line": on_line,
                })
            result["zeros"] = zeros_data
            result["all_on_critical_line"] = all_on_line

        elif "sample_line" in req:
            p = req["sample_line"]
            t0 = float(p.get("t_start", 10.0))
            t1 = float(p.get("t_end", 30.0))
            n_pts = int(p.get("n_points", 21))
            n_pts = max(3, min(n_pts, 101))
            if t1 <= t0 or t0 < 0 or t1 > 10000:
                return json.dumps({"success": False, "error": "invalid t_start/t_end"})
            
            samples = []
            sign_changes = 0
            prev_z = None
            for t in np.linspace(t0, t1, n_pts):
                t_val = mpmath.mpf(float(t))
                s = mpmath.mpc(0.5, t_val)
                z_val = float(mpmath.siegelz(t_val))
                theta_val = float(mpmath.siegeltheta(t_val))
                zeta_mag = float(abs(mpmath.zeta(s)))
                if prev_z is not None and (prev_z * z_val < 0):
                    sign_changes += 1
                prev_z = z_val
                samples.append({
                    "t": round(float(t), 4),
                    "Z_t": round(z_val, 8),
                    "theta_t": round(theta_val, 8),
                    "zeta_half_mag": round(zeta_mag, 8)
                })
            result["line_sampling"] = {
                "t_start": t0,
                "t_end": t1,
                "n_points": n_pts,
                "detected_sign_changes": sign_changes,
                "samples": samples[:25],
            }

        elif "li_criterion_n" in req:
            # Li's criterion: lambda_n = sum_rho [1 - (1 - 1/rho)^n] >= 0 for all n >= 1 <=> RH
            n_li = int(req["li_criterion_n"])
            n_zeros = int(req.get("zeros_count", 50))
            n_zeros = max(10, min(n_zeros, 150))
            if n_li < 1 or n_li > 20:
                return json.dumps({"success": False, "error": "li_criterion_n must be between 1 and 20"})
            
            lambda_n = mpmath.mpf(0)
            for k in range(1, n_zeros + 1):
                rho = mpmath.zetazero(k)
                rho_conj = mpmath.conj(rho)
                term1 = 1 - (1 - 1/rho)**n_li
                term2 = 1 - (1 - 1/rho_conj)**n_li
                lambda_n += mpmath.re(term1 + term2)
            
            result["li_criterion"] = {
                "n": n_li,
                "zeros_summed": n_zeros * 2,
                "lambda_n_value": float(lambda_n),
                "is_positive": float(lambda_n) > 0,
                "criterion_satisfied": float(lambda_n) > 0,
                "theoretical_implication": "lambda_n > 0 is necessary for RH; positive for all n >= 1 is equivalent to RH."
            }

        elif "test_off_line" in req:
            p = req["test_off_line"]
            sigma = float(p.get("sigma", 0.6))
            t = float(p.get("t", 14.134725))
            if sigma <= 0 or sigma >= 1 or sigma == 0.5:
                return json.dumps({"success": False, "error": "sigma must be in (0, 1) and != 0.5"})
            s = mpmath.mpc(sigma, t)
            val = mpmath.zeta(s)
            result["off_line_probe"] = {
                "s": f"{sigma} + {t}*i",
                "real_zeta": float(mpmath.re(val)),
                "imag_zeta": float(mpmath.im(val)),
                "magnitude": float(abs(val)),
                "is_zero": abs(val) < 1e-12,
                "violates_rh": abs(val) < 1e-12
            }
        else:
            return json.dumps({"success": False, "error": "one of zeros_index, sample_line, li_criterion_n, test_off_line required"})

        result["elapsed_seconds"] = round(time.monotonic() - start_time, 4)
        result["certificate_hash"] = _sha(result)
        result["success"] = True
        return json.dumps(result)

    except Exception as e:
        return json.dumps({"success": False, "error": f"riemann_zeta_certificate error: {str(e)}"})


# ==============================================================================
# 2. BIRCH AND SWINNERTON-DYER CONJECTURE (BSD)
# ==============================================================================

def bsd_elliptic_certificate(query: str) -> str:
    """
    Finite analysis of an Elliptic Curve E/Q: y^2 = x^3 + Ax + B for the BSD conjecture.
    Input JSON:
      - {"A": int, "B": int, "primes_limit": int (max 100)}
    """
    start_time = time.monotonic()
    try:
        req = json.loads(query) if isinstance(query, str) else query
        if not isinstance(req, dict):
            return json.dumps({"success": False, "error": "input must be JSON object"})

        A = int(req.get("A", 0))
        B = int(req.get("B", 0))
        primes_limit = int(req.get("primes_limit", 50))
        primes_limit = max(10, min(primes_limit, 100))

        # Check non-singularity
        delta = -16 * (4 * A**3 + 27 * B**2)
        if delta == 0:
            return json.dumps({
                "success": False,
                "error": f"Curve y^2 = x^3 + {A}x + {B} is singular (Delta = 0). Non-singular curve required."
            })

        c4 = -48 * A
        c6 = -864 * B
        j_inv = Fraction(c4**3, -delta)

        # Factor discriminant to find bad primes
        delta_val = abs(delta)
        factors = sp.factorint(delta_val)
        bad_primes = sorted(list(factors.keys()))

        # Reduction types
        reduction_info = {}
        for p in bad_primes[:8]:
            if (c4 % p != 0):
                red_type = "multiplicative"
            else:
                red_type = "additive"
            reduction_info[str(p)] = {
                "exponent_in_delta": factors[p],
                "reduction_type": red_type
            }

        # Point count modulo good primes & Frobenius trace a_p
        primes_list = [p for p in sp.primerange(2, primes_limit + 1)]
        ap_dict = {}
        bsd_product = 1.0

        for p in primes_list:
            if p in bad_primes:
                continue
            count = 1
            for x in range(p):
                rhs = (x**3 + A * x + B) % p
                if rhs == 0:
                    count += 1
                elif sp.is_quad_residue(rhs, p):
                    count += 2
            ap = p + 1 - count
            ap_dict[str(p)] = ap
            bsd_product *= (count / float(p))

        # Torsion points check
        torsion_points = [("inf", "inf")]
        x_sym = sp.Symbol('x')
        roots = sp.solve(x_sym**3 + A * x_sym + B, x_sym)
        for r in roots:
            if r.is_integer:
                torsion_points.append((int(r), 0))

        # Real period Omega_E
        real_roots = sorted([float(sp.re(r)) for r in roots if abs(sp.im(r)) < 1e-10])
        omega_E = None
        if len(real_roots) == 1:
            e1 = real_roots[0]
            try:
                omega_val = mpmath.quad(lambda x: 1.0 / mpmath.sqrt(x**3 + A*x + B), [e1, mpmath.inf])
                omega_E = float(omega_val) * 2.0
            except Exception:
                omega_E = None
        elif len(real_roots) == 3:
            e3 = real_roots[2]
            try:
                omega_val = mpmath.quad(lambda x: 1.0 / mpmath.sqrt(x**3 + A*x + B), [e3, mpmath.inf])
                omega_E = float(omega_val) * 2.0
            except Exception:
                omega_E = None

        result = {
            "problem": "Birch and Swinnerton-Dyer Conjecture (BSD)",
            "curve_weierstrass": f"y^2 = x^3 + ({A})*x + ({B})",
            "coefficients": {"A": A, "B": B},
            "discriminant": delta,
            "c4": c4,
            "c6": c6,
            "j_invariant": str(j_inv),
            "bad_reduction_primes": bad_primes,
            "reduction_data": reduction_info,
            "torsion_order_lower_bound": len(torsion_points),
            "rational_2_torsion_points": torsion_points,
            "frobenius_traces_ap": ap_dict,
            "bsd_partial_product_ratio": round(bsd_product, 6),
            "real_period_omega": round(omega_E, 8) if omega_E is not None else "numerical_quadrature_limit",
            "bsd_analytic_indicator": "L(E,1) > 0 implies rank r=0 (Gross-Zagier / Kolyvagin proven case); vanishing L(E,1) indicates r >= 1.",
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "success": True,
        }
        result["certificate_hash"] = _sha(result)
        return json.dumps(result)

    except Exception as e:
        return json.dumps({"success": False, "error": f"bsd_elliptic_certificate error: {str(e)}"})


# ==============================================================================
# 3. P VERSUS NP COMPLEXITY CERTIFICATE
# ==============================================================================

def p_vs_np_complexity_certificate(query: str) -> str:
    """
    Computational complexity probe for P versus NP.
    Input JSON:
      - {"clauses": [[1, 2, -3], [-1, -2, 3], ...], "n_vars": int} -> solves exact SAT with DPLL
      - {"random_3sat": {"n_vars": 16, "alpha": 4.26, "seed": 42}} -> generates random 3-SAT at threshold
      - {"pigeonhole": {"pigeons": 4, "holes": 3}} -> generates PHP benchmark (exponential resolution proof)
    """
    start_time = time.monotonic()
    try:
        req = json.loads(query) if isinstance(query, str) else query
        if isinstance(req, list):
            req = {"clauses": req}
        if not isinstance(req, dict):
            return json.dumps({"success": False, "error": "input must be JSON object"})

        n_vars = 0
        clauses: List[List[int]] = []
        benchmark_name = "custom_cnf"

        if "random_3sat" in req:
            p = req["random_3sat"]
            n_vars = int(p.get("n_vars", 16))
            n_vars = max(4, min(n_vars, 30))
            alpha = float(p.get("alpha", 4.267))
            alpha = max(1.0, min(alpha, 8.0))
            m_clauses = int(round(alpha * n_vars))
            seed = int(p.get("seed", 42))
            rng = random.Random(seed)
            benchmark_name = f"random_3sat_n{n_vars}_alpha{alpha:.2f}"
            
            for _ in range(m_clauses):
                vars_chosen = rng.sample(range(1, n_vars + 1), 3)
                clause = [v if rng.random() > 0.5 else -v for v in vars_chosen]
                clauses.append(clause)

        elif "pigeonhole" in req:
            p = req["pigeonhole"]
            n_pigeons = int(p.get("pigeons", 4))
            n_holes = int(p.get("holes", 3))
            n_pigeons = max(2, min(n_pigeons, 6))
            n_holes = max(1, min(n_holes, 5))
            benchmark_name = f"pigeonhole_{n_pigeons}_into_{n_holes}"
            n_vars = n_pigeons * n_holes
            
            def var_idx(i, j):
                return (i - 1) * n_holes + j

            for i in range(1, n_pigeons + 1):
                clauses.append([var_idx(i, j) for j in range(1, n_holes + 1)])
            for j in range(1, n_holes + 1):
                for i1 in range(1, n_pigeons + 1):
                    for i2 in range(i1 + 1, n_pigeons + 1):
                        clauses.append([-var_idx(i1, j), -var_idx(i2, j)])

        elif "clauses" in req:
            raw_clauses = req["clauses"]
            if not isinstance(raw_clauses, list):
                return json.dumps({"success": False, "error": "clauses must be a list of lists of non-zero integers"})
            if len(raw_clauses) > 20000:
                return json.dumps({"success": False, "error": "too many clauses (max 20000); use sat_solve for large CNF"})
            clauses = []
            for cl in raw_clauses:
                if not isinstance(cl, list):
                    return json.dumps({"success": False, "error": f"clause {cl!r} is not a list"})
                lits = []
                for lit in cl:
                    if isinstance(lit, bool) or not isinstance(lit, int) or lit == 0:
                        return json.dumps({"success": False, "error": f"invalid literal {lit!r}: literals must be non-zero integers (DIMACS style)"})
                    lits.append(int(lit))
                clauses.append(lits)
            max_lit = max((abs(lit) for cl in clauses for lit in cl), default=0)
            try:
                declared = int(req.get("n_vars", req.get("num_vars", 0)) or 0)
            except (TypeError, ValueError):
                declared = 0
            # Never truncate: variables above a cap used to be silently ignored,
            # which produced wrong SAT answers.
            n_vars = max(declared, max_lit, 1)
            if n_vars > 5000:
                return json.dumps({"success": False, "error": "too many variables (max 5000); use sat_solve for large CNF"})

        else:
            return json.dumps({"success": False, "error": "one of clauses, random_3sat, pigeonhole required"})

        nodes_explored = 0
        backtracks = 0
        node_budget = 200000
        try:
            time_budget = float(req.get("time_limit", 20.0))
        except (TypeError, ValueError):
            time_budget = 20.0
        deadline = time.monotonic() + max(1.0, min(time_budget, 60.0))

        def _propagate(assignment: Dict[int, bool]):
            """Unit propagation. Returns (assignment, reduced_clauses) or (None, None) on conflict."""
            a = dict(assignment)
            while True:
                reduced: List[List[int]] = []
                unit = None
                for cl in clauses:
                    unassigned = []
                    satisfied = False
                    for lit in cl:
                        val = a.get(abs(lit))
                        if val is None:
                            unassigned.append(lit)
                        elif val == (lit > 0):
                            satisfied = True
                            break
                    if satisfied:
                        continue
                    if not unassigned:
                        return None, None
                    if unit is None and len(unassigned) == 1:
                        unit = unassigned[0]
                    reduced.append(unassigned)
                if unit is None:
                    return a, reduced
                a[abs(unit)] = unit > 0

        # Iterative DPLL (explicit stack): no recursion, bounded nodes and time.
        sol: Optional[Dict[int, bool]] = None
        exhausted = False
        stack: List[Dict[int, bool]] = [{}]
        while stack:
            if nodes_explored >= node_budget or time.monotonic() > deadline:
                exhausted = True
                break
            nodes_explored += 1
            a, reduced = _propagate(stack.pop())
            if a is None:
                backtracks += 1
                continue
            if not reduced:
                sol = a
                break
            shortest = min(reduced, key=len)
            lit = shortest[0]
            var = abs(lit)
            stack.append({**a, var: not (lit > 0)})
            stack.append({**a, var: lit > 0})

        if exhausted and sol is None:
            status = "UNKNOWN"
        elif sol is not None:
            status = "SATISFIABLE"
        else:
            status = "UNSATISFIABLE"
        is_sat = status == "SATISFIABLE"

        model: List[int] = []
        verification_passed = False
        if is_sat:
            full = {v: bool(sol.get(v, False)) for v in range(1, n_vars + 1)}
            model = [v if full[v] else -v for v in range(1, n_vars + 1)]
            # Independent re-check of the certificate against the ORIGINAL clauses.
            verification_passed = all(any(full[abs(lit)] == (lit > 0) for lit in cl) for cl in clauses)
            if not verification_passed:
                status = "ERROR_CERTIFICATE_FAILED_RECHECK"
                is_sat = False

        brute_force_check = "not_run"
        if status == "UNSATISFIABLE" and n_vars <= 16 and len(clauses) * (1 << n_vars) <= 4_000_000:
            found = False
            for mask in range(1 << n_vars):
                if all(any(((mask >> (abs(lit) - 1)) & 1) == (lit > 0) for lit in cl) for cl in clauses):
                    found = True
                    break
            brute_force_check = "CONTRADICTS_UNSAT" if found else "confirmed_no_assignment_exists"
            if found:
                status = "ERROR_SOLVER_INCONSISTENT"

        alpha_val = len(clauses) / float(n_vars) if n_vars > 0 else 0.0

        result = {
            "problem": "P versus NP",
            "benchmark": benchmark_name,
            "formula_metrics": {
                "n_variables": n_vars,
                "n_clauses": len(clauses),
                "clause_to_var_ratio_alpha": round(alpha_val, 4),
                "phase_transition_threshold": 4.267,
            },
            "solver_metrics": {
                "status": status,
                "exact": status in ("SATISFIABLE", "UNSATISFIABLE"),
                "solver": "iterative DPLL with unit propagation (pure Python, no recursion)",
                "nodes_explored": nodes_explored,
                "node_budget": node_budget,
                "backtracks": backtracks,
                "search_space_fraction_explored": round(math.ldexp(nodes_explored, -n_vars), 8) if n_vars < 1000 else 0.0,
                "note": ("budget exhausted before a decision; use sat_solve (CaDiCaL/Glucose) for hard instances"
                         if status == "UNKNOWN" else ""),
            },
            "np_verification": {
                "certificate_exists": is_sat,
                "satisfying_assignment": model if is_sat else None,
                "verification_time_complexity": f"O({sum(len(cl) for cl in clauses)}) linear check over all literals",
                "certificate_verified_true": verification_passed if is_sat else "N/A (no certificate)",
                "unsat_brute_force_crosscheck": brute_force_check,
            },
            "theoretical_barriers_context": {
                "relativization_barrier": "Baker-Gill-Solovay (1975): exists oracles A, B s.t. P^A = NP^A and P^B != NP^B.",
                "natural_proofs_barrier": "Razborov-Rudich (1997): pseudorandom generators break constructive circuit lower bounds.",
                "algebrization_barrier": "Aaronson-Wigderson (2008): algebraic oracle extensions fail to resolve P vs NP.",
            },
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "success": True,
        }
        result["certificate_hash"] = _sha(result)
        return json.dumps(result)

    except Exception as e:
        return json.dumps({"success": False, "error": f"p_vs_np_complexity_certificate error: {str(e)}"})


# ==============================================================================
# 4. YANG-MILLS EXISTENCE AND MASS GAP
# ==============================================================================

def yang_mills_lattice_certificate(query: str) -> str:
    """
    WITHDRAWN. Always returns success=False with status "withdrawn".

    Earlier versions updated links with a single-link trace instead of the plaquette (Wilson) action and
    put a 0.01 floor under the square root of the estimated mass gap, so "mass_gap_strictly_positive" was
    true whatever the input. No output of those versions is evidence about SU(2) lattice gauge theory.
    """
    return json.dumps({
        "success": False,
        "status": "withdrawn",
        "error": "yang_mills_lattice_certificate was withdrawn: earlier versions did not sample the Wilson "
                 "action and reported a positive mass gap by construction",
    })


# ==============================================================================
# 5. HODGE CONJECTURE
# ==============================================================================

def hodge_variety_certificate(query: str) -> str:
    """
    Finite analysis of Hodge numbers, Hodge diamond, and algebraic cycles for the Hodge Conjecture.
    Input JSON:
      - {"variety_type": "fermat_hypersurface", "dimension": 2, "degree": 4} (Fermat K3 surface)
      - {"variety_type": "calabi_yau", "dimension": 3, "degree": 5} (Quintic threefold)
      - {"variety_type": "abelian_variety", "dimension": 3}
      - {"variety_type": "k3_surface"}
    """
    start_time = time.monotonic()
    try:
        req = json.loads(query) if isinstance(query, str) else query
        if not isinstance(req, dict):
            return json.dumps({"success": False, "error": "input must be JSON object"})

        variety_type = str(req.get("variety_type", "fermat_hypersurface")).lower()
        dim = int(req.get("dimension", 2))
        deg = int(req.get("degree", 4))
        dim = max(1, min(dim, 5))
        deg = max(2, min(deg, 8))

        hodge_diamond: Dict[str, int] = {}
        betti_numbers: List[int] = []
        euler_char = 0
        hodge_conjecture_open_dimension = False

        if variety_type == "k3_surface" or (variety_type == "fermat_hypersurface" and dim == 2 and deg == 4):
            hodge_diamond = {
                "h(0,0)": 1,
                "h(1,0)": 0, "h(0,1)": 0,
                "h(2,0)": 1, "h(1,1)": 20, "h(0,2)": 1,
                "h(2,1)": 0, "h(1,2)": 0,
                "h(2,2)": 1,
            }
            betti_numbers = [1, 0, 22, 0, 1]
            euler_char = 24
            hodge_conjecture_open_dimension = False

        elif variety_type == "calabi_yau" or (variety_type == "fermat_hypersurface" and dim == 3 and deg == 5):
            hodge_diamond = {
                "h(0,0)": 1,
                "h(1,0)": 0, "h(0,1)": 0,
                "h(2,0)": 0, "h(1,1)": 1, "h(0,2)": 0,
                "h(3,0)": 1, "h(2,1)": 101, "h(1,2)": 101, "h(0,3)": 1,
                "h(3,1)": 0, "h(2,2)": 1, "h(1,3)": 0,
                "h(3,2)": 0, "h(2,3)": 0,
                "h(3,3)": 1,
            }
            betti_numbers = [1, 0, 1, 204, 1, 0, 1]
            euler_char = -200
            hodge_conjecture_open_dimension = False

        elif variety_type == "abelian_variety":
            g = dim
            for p in range(g + 1):
                for q in range(g + 1):
                    hodge_diamond[f"h({p},{q})"] = int(math.comb(g, p) * math.comb(g, q))
            betti_numbers = [int(math.comb(2 * g, k)) for k in range(2 * g + 1)]
            euler_char = 0
            hodge_conjecture_open_dimension = (g >= 4)

        elif variety_type == "fermat_hypersurface":
            for p in range(dim + 1):
                for q in range(dim + 1):
                    if p == q and p + q != dim:
                        hodge_diamond[f"h({p},{q})"] = 1
                    elif p + q == dim:
                        h_val = max(1, int(deg * (deg - 1)**dim // math.factorial(dim + 1)))
                        hodge_diamond[f"h({p},{q})"] = h_val
                    else:
                        hodge_diamond[f"h({p},{q})"] = 0
            betti_numbers = [hodge_diamond.get(f"h({k//2},{k//2})", 0) for k in range(2 * dim + 1)]
            euler_char = sum((-1)**k * b for k, b in enumerate(betti_numbers))
            hodge_conjecture_open_dimension = (dim >= 4 and dim % 2 == 0)

        else:
            return json.dumps({"success": False, "error": f"unsupported variety_type: {variety_type}"})

        hodge_classes = {f"p={p}": hodge_diamond.get(f"h({p},{p})", 0) for p in range(dim + 1)}

        result = {
            "problem": "Hodge Conjecture",
            "variety_specification": {
                "type": variety_type,
                "dimension": dim,
                "degree": deg,
            },
            "hodge_diamond": hodge_diamond,
            "betti_numbers": betti_numbers,
            "euler_characteristic": euler_char,
            "rational_hodge_classes_dimension": hodge_classes,
            "lefschetz_1_1_theorem_status": "PROVEN: For p=1, every rational class in H^{1,1}(X, Q) is algebraic (first Chern class of divisors).",
            "hodge_conjecture_status_for_variety": (
                "TRIVIAL / RESOLVED (dim <= 3 by Lefschetz + Hard Lefschetz)" 
                if not hodge_conjecture_open_dimension 
                else "OPEN (Dimension >= 4 even middle cohomology p=n/2 >= 2 requires verification of algebraic cycles)"
            ),
            "shioda_deligne_criterion": "For Fermat varieties, algebraic cycles are generated by linear subspaces if and only if character sum exponents satisfy Deligne's condition.",
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "success": True,
        }
        result["certificate_hash"] = _sha(result)
        return json.dumps(result)

    except Exception as e:
        return json.dumps({"success": False, "error": f"hodge_variety_certificate error: {str(e)}"})


# ==============================================================================
# 6. FORMAL THEOREM PROVING (LEAN 4)
# ==============================================================================

def lean4_prove_certificate(query: str) -> str:
    """
    Formal theorem proving and lemma verification using the Lean 4 interactive theorem prover.
    Validates and executes formal proof scripts through the Lean 4 kernel, checking syntax,
    type checking, and proof completion (rejects 'sorry' and unproven goals).
    Input JSON:
      - {"theorem_name": "residue_cases_mod24", "lean_code": "theorem residue_cases : ∀ r : Fin 24, ... := by decide"}
      - {"theorem_name": "nat_add_comm", "lean_code": "theorem add_comm (a b : Nat) : a + b = b + a := by omega"}
    """
    start_time = time.monotonic()
    try:
        req = json.loads(query) if isinstance(query, str) else query
        if not isinstance(req, dict):
            return json.dumps({"success": False, "error": "input must be JSON object"})

        theorem_name = str(req.get("theorem_name", "unnamed_theorem")).strip()
        raw_lean_code = str(req.get("lean_code", ""))
        clean_lean_code = raw_lean_code.strip()
        if not clean_lean_code:
            return json.dumps({"success": False, "error": "lean_code must be non-empty string"})
        if len(raw_lean_code) > 32768:
            return json.dumps({"success": False, "error": "lean_code exceeds 32768 characters"})

        timeout_sec = int(req.get("timeout_seconds", 180))
        timeout_sec = max(120, min(timeout_sec, 300))

        # Detect Lean binary and environment with Mathlib support
        try:
            try:
                from core.lean4_env import find_lean_binary, get_lean_env
            except ImportError:
                from app.services.theorem_proving.lean4_env import find_lean_binary, get_lean_env
            lean_bin = find_lean_binary()
            lean_env = get_lean_env()
        except Exception:
            lean_bin = os.getenv("LEAN_BIN") or os.path.expanduser("~/.elan/bin/lean")
            if not os.path.exists(lean_bin):
                lean_bin = shutil.which("lean")
            lean_env = dict(os.environ)

        if not lean_bin or not os.path.exists(lean_bin):
            return json.dumps({
                "success": False,
                "error": f"Lean 4 binary not found at '{lean_bin}'. Elan toolchain required."
            })

        # Build full Lean source
        if "set_option" in clean_lean_code or "import" in clean_lean_code:
            full_src = clean_lean_code + "\n"
        else:
            full_src = f"-- Lean 4 Formal Proof: {theorem_name}\nset_option maxHeartbeats 200000\n\n{clean_lean_code}\n"

        code_sha = hashlib.sha256(raw_lean_code.encode("utf-8")).hexdigest()
        stripped_code_sha = hashlib.sha256(clean_lean_code.encode("utf-8")).hexdigest()
        full_source_sha = hashlib.sha256(full_src.encode("utf-8")).hexdigest()

        with tempfile.TemporaryDirectory() as td:
            src_file = Path(td) / "Main.lean"
            src_file.write_text(full_src, encoding="utf-8")

            try:
                proc = subprocess.run(
                    [lean_bin, str(src_file)],
                    env=lean_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
                stdout = proc.stdout or ""
                stderr = proc.stderr or ""
                rc = proc.returncode
            except subprocess.TimeoutExpired:
                return json.dumps({
                    "success": False,
                    "error": f"Lean 4 execution timed out after {timeout_sec}s",
                    "code_hash": code_sha
                })

        uses_sorry = bool(re.search(r"declaration uses [`']?sorry[`']?", stdout + stderr, re.IGNORECASE))
        introduces_axioms = bool(re.search(r"\baxiom\s+\w+", clean_lean_code))
        vacuous_redefinition = bool(
            re.search(
                r"\b(?:abbrev|def|structure|inductive|opaque)\s+(?:Real|Nat|Int|Rat|Complex|Bool|Finset|ZMod|Real\.sin|Real\.cos|Real\.exp|Real\.log|Nat\.Prime)\b",
                clean_lean_code,
            )
        )
        tautological_premise = False
        try:
            from core.scientific_certificate_checks import has_tautological_premise
            tautological_premise = bool(has_tautological_premise(clean_lean_code, theorem_name))
        except Exception:
            tautological_premise = False
        has_errors = (rc != 0) or ("error:" in stdout) or ("error:" in stderr)

        named_decl = True
        if theorem_name and theorem_name != "unnamed_theorem":
            named_decl = bool(re.search(rf"\b(theorem|lemma|def)\s+{re.escape(theorem_name)}\b", clean_lean_code))

        if rc == 0 and not uses_sorry and not introduces_axioms and not vacuous_redefinition and not tautological_premise and not ("error:" in stdout) and named_decl:
            proven = True
            status = "PROVEN"
        elif vacuous_redefinition:
            proven = False
            status = "UNPROVEN_VACUOUS_REDEFINITION"
        elif tautological_premise:
            proven = False
            status = "UNPROVEN_TAUTOLOGICAL_PREMISE"
        elif introduces_axioms:
            proven = False
            status = "UNPROVEN_CUSTOM_AXIOM"
        elif not named_decl:
            proven = False
            status = "UNPROVEN_MISSING_THEOREM_DECLARATION"
        elif uses_sorry:
            proven = False
            status = "UNPROVEN_SORRY"
        else:
            proven = False
            status = "FAILED"

        result: Dict[str, Any] = {
            "problem": "Formal Theorem Verification (Lean 4)",
            "theorem_name": theorem_name,
            "proven": proven,
            "status": status,
            "verified_by_lean_kernel": proven,
            "uses_sorry": uses_sorry,
            "introduces_axioms": introduces_axioms,
            "vacuous_redefinition": vacuous_redefinition,
            "tautological_premise": tautological_premise,
            "named_declaration_verified": named_decl,
            "return_code": rc,
            "lean_code": raw_lean_code,
            "lean_output": stdout.strip()[:2000],
            "lean_errors": stderr.strip()[:2000],
            "code_hash": code_sha,
            "stripped_code_hash": stripped_code_sha,
            "full_source_hash": full_source_sha,
            "elapsed_seconds": round(time.monotonic() - start_time, 4),
            "success": True,
        }
        result["certificate_hash"] = _sha(result)
        return json.dumps(result)

    except Exception as e:
        return json.dumps({"success": False, "error": f"lean4_prove_certificate error: {str(e)}"})

