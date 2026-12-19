"""
Domain: Additive Combinatorics & Number Theory
Allocated to Agents 01 and 02.

- Agent 01: Minimum Difference Bases k(n) (Exact Integer Set Coverage)
- Agent 02: Continuous Autocorrelation Constant C(f) (Exact Rational Arithmetic)
"""
from __future__ import annotations

import json
from fractions import Fraction as F
from typing import Dict, Any, List, Tuple
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.autocorrelation_exact_20260906.verifier import (
    parse_function,
    evaluate_function,
)

try:
    from .candidate_contracts import baseline_path, autocorrelation_baseline, parse_proposal
except ImportError:
    from candidate_contracts import baseline_path, autocorrelation_baseline, parse_proposal
CANDIDATE_FILE = baseline_path()
INCUMBENT_AUTOCORR_CERT = autocorrelation_baseline()
INCUMBENT_AUTOCORR_RATIO = F(INCUMBENT_AUTOCORR_CERT["exact_ratio"])
INCUMBENT_AUTOCORR_FLOAT = float(INCUMBENT_AUTOCORR_RATIO)


# =========================================================================
# AGENT 01: DIFFERENCE BASES k(n)
# =========================================================================

def verify_difference_basis(basis: List[int], target_n: int) -> Dict[str, Any]:
    """
    Verifies that for A = sorted(basis), the set of differences {|x - y| : x, y in A}
    covers all integers {1, 2, ..., target_n}.
    Uses exact integer bitset math.
    """
    if type(target_n) is not int or not 1 <= target_n <= 10000:
        return {"valid": False, "reason": "target_n must be an integer in 1..10000"}
    if not isinstance(basis, list) or not 2 <= len(basis) <= 256:
        return {"valid": False, "reason": "Basis must have at least 2 elements"}
    if any(type(x) is not int or not 0 <= x <= 1000000 for x in basis):
        return {"valid": False, "reason": "All elements must be nonnegative integers"}
    
    sorted_basis = sorted(set(basis))
    diffs = set()
    for i in range(len(sorted_basis)):
        for j in range(i + 1, len(sorted_basis)):
            diffs.add(sorted_basis[j] - sorted_basis[i])
            
    missing = [d for d in range(1, target_n + 1) if d not in diffs]
    is_valid = len(missing) == 0
    span = sorted_basis[-1] - sorted_basis[0]
    
    return {
        "valid": is_valid,
        "k": len(sorted_basis),
        "target_n": target_n,
        "span": span,
        "missing_count": len(missing),
        "missing_sample": missing[:5],
        "basis": sorted_basis,
    }


def build_diff_basis_prompt(target_n: int, current_best_k: int) -> Tuple[str, str, float]:
    strat = "Exact Difference Basis Optimization"
    prompt = f"""You are an additive number theorist constructing a minimal difference basis for target n = {target_n}.
A difference basis A is a set of integers such that {{|a - b| : a, b in A}} contains all integers from 1 to {target_n}.
Current best known size is k = {current_best_k}.
Construct a valid difference basis with k < {current_best_k} elements (or k = {current_best_k} with minimal span).
Think about Singer difference sets, Golomb rulers, or Mian-Chowla sequences.
Output ONLY a JSON array of sorted integers: [0, a1, a2, ..., ak]
"""
    return strat, prompt, 0.5


def parse_diff_basis_from_text(text: str) -> List[int]:
    try:
        return sorted(set(parse_proposal('difference',text)))
    except (ValueError,TypeError,RecursionError):
        return []


# =========================================================================
# AGENT 02: AUTOCORRELATION CONSTANT C(f)
# =========================================================================

def evaluate_autocorr_witness(heights: List[int], denom: int, d: F) -> Tuple[bool, F, float]:
    if (not isinstance(heights, list) or not 1 <= len(heights) <= 4096 or
            any(type(h) is not int or not 0 <= h <= 1000000000 for h in heights) or
            type(denom) is not int or not 1 <= denom <= 1000000000 or
            not isinstance(d, F) or not 0 < d <= 2):
        return False, F(0), 0.0
    doc = {
        "constant": "C6.6_min_autocorrelation",
        "functional": "min_{0<=t<=1} int f(x)f(x+t) dx / (int f)^2",
        "n": len(heights),
        "snap_denom": denom,
        "d": str(d),
        "W": str(d * len(heights)),
        "heights_over_denom": [str(F(h, denom)) for h in heights],
    }
    try:
        z, snap_denom, d_val = parse_function(doc)
        res = evaluate_function(z, snap_denom, d_val)
        ratio = res["exact_ratio"]
        return True, ratio, float(ratio)
    except Exception as e:
        return False, F(0), 0.0


def build_autocorr_prompt(best_ratio: F) -> Tuple[str, str, float]:
    doc=autocorrelation_baseline()
    return ('Pinned rational step function perturbation',
            'Use the pinned release witness; its exact baseline ratio is '+str(doc['exact_ratio'])+'. '
            'Propose 1..6 JSON pairs [index,integer_delta] with distinct zero-based indices '
            f'in [0,{doc["n"]-1}] and deltas in [-2,2] units of 1/{doc["snap_denom"]}. '
            'Caller-supplied scores are not promoted to a verified record. '
            'Return only the JSON array. Baseline heights: '+json.dumps(doc['heights_over_denom']),0.6)


def parse_autocorr_deltas(text: str) -> List[Tuple[int, int]]:
    try:
        return [tuple(p) for p in parse_proposal('autocorrelation',text)]
    except (ValueError,TypeError,RecursionError):
        return []
