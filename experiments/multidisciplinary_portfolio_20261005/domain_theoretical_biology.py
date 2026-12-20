"""
Domain: Theoretical Biology & Evolutionary Dynamics
Allocated to Agent 09.

Focus:
- Exact diploid viability-selection dynamics with heterozygote advantage / selection pressure.
- Exact rational allele frequency trajectories.
- Fail-closed verification via atlas.app.population_selection_verifier.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from fractions import Fraction
from typing import Dict, Any, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from atlas.app.population_selection_certificate import produce_population_selection_certificate
from atlas.app.population_selection_verifier import verify_population_selection_certificate


def evaluate_population_selection(p0: str, wAA: str, wAa: str, waa: str, generations: int = 4) -> Dict[str, Any]:
    """
    Computes exact diploid viability-selection trajectory and audits via independent verifier.
    """
    req = {
        "generations": generations,
        "p0": p0,
        "wAA": wAA,
        "wAa": wAa,
        "waa": waa,
    }
    try:
        cert = produce_population_selection_certificate(req)
        audit = verify_population_selection_certificate(cert, expected_input=req)
        if audit.get("valid"):
            p_final = cert["summary"]["p_final"]
            p_initial = cert["summary"]["p_initial"]
            delta_p = cert["summary"]["delta_p"]
            return {
                "valid": True,
                "classification": "verified_finite_model_trajectory",
                "input": cert["input"],
                "certificate": cert,
                "independent_audit": audit,
                "empirical_validation": False,
                "novelty_verified": False,
                "generations": generations,
                "p_initial": p_initial,
                "p_final": p_final,
                "p_final_float": float(Fraction(p_final)),
                "delta_p": delta_p,
                "delta_p_float": float(Fraction(delta_p)),
                "transitions_verified": audit.get("transitions_verified", 0),
                "cert_summary": cert["summary"],
            }
        else:
            return {"valid": False, "failures": audit.get("failures", [])}
    except Exception as e:
        return {"valid": False, "reason": str(e)}


def build_biology_prompt(best_delta: float) -> Tuple[str, str, float]:
    strat = "Finite diploid viability-selection trajectory"
    prompt = f"""You are a theoretical evolutionary biologist studying discrete diploid viability selection under constant genotype viability weights.
We want to maximize the magnitude of directional allele shift |delta_p| = |p_final - p0| across 4 generations.
Current largest shift verified: |delta_p| = {best_delta:.6f}.
Model parameters require:
- p0: initial frequency of allele A in (0, 1), e.g. "1/4"
- wAA, wAa, waa: positive relative fitnesses (rational strings), e.g. wAa = "1", wAA = "3/4", waa = "1/2"
- generations: 4
Propose a finite model instance. No equilibrium stability, asymptotic convergence, biological applicability or novelty is certified.
Output ONLY a JSON object:
{{"p0": "1/4", "wAA": "3/4", "wAa": "1", "waa": "1/2", "rationale": "short explanation"}}
"""
    return strat, prompt, 0.6


def parse_biology_response(text):
    try:
        try:
            from .strict_inputs import parse_json
        except ImportError:
            from strict_inputs import parse_json
        d = parse_json(text)
        keys = ("p0", "wAA", "wAa", "waa")
        if isinstance(d, dict) and all(type(d.get(k)) in (str, int) for k in keys):
            return {k: str(d[k]) for k in keys}
    except (ValueError, TypeError, RecursionError):
        pass
    return {}
