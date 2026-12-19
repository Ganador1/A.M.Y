"""Unverified complexity hypotheses and canonical finite truth tables.

No barrier bypass, circuit lower bound, citation or novelty is certified.
Optional literature retrieval is separate from verification.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Dict, Any, List, Tuple
try:
    from .strict_inputs import parse_json
except ImportError:
    from strict_inputs import parse_json

QUERIES = [
    "P vs NP lower bounds barriers",
    "circuit complexity natural proofs Razborov Rudich",
    "algebrization barrier Aaronson Wigderson",
    "geometric complexity theory Mulmuley Sohoni",
    "depth entropy separation P vs NP",
    "monotone circuit lower bounds clique",
    "unconditional circuit lower bounds TC0",
]


async def fetch_complexity_literature(cycle: int) -> List[Dict[str, Any]]:
    from core.literature_search import search_literature_async
    query = QUERIES[cycle % len(QUERIES)]
    try:
        res = await search_literature_async(query, domain="mathematics", max_results=3)
        return res.get("papers", [])
    except Exception as e:
        return []


def build_p_vs_np_prompt(cycle: int, papers: List[Dict[str, Any]], best_findings: List[str]) -> Tuple[str, str, float]:
    paper_summary = ""
    if papers:
        paper_summary = "Relevant Recent Literature:\n" + "\n".join(
            f"- '{p.get('title')}' ({p.get('year')}) by {', '.join(p.get('authors', [])[:2])}: {p.get('abstract', '')[:180]}..."
            for p in papers[:2]
        )

    strategy_names = [
        "Circuit Lower Bounds & Natural Proofs Circumvention",
        "Geometric Complexity Theory (GCT) & Symmetries",
        "Algebrization Barrier Bypass via Non-Algebrizing Techniques",
        "Depth Entropy & Fine-Grained Complexity Separation",
        "Meta-Complexity & Hardness Magnification",
    ]
    strat = strategy_names[cycle % len(strategy_names)]

    prompt = f"""You are a world-class theoretical computer scientist and complexity theorist focused entirely on the P vs NP problem (Moonshot Research Initiative).
Approach for this exploration cycle: {strat}

{paper_summary}

Analyze a candidate mathematical pathway or unconditional lower bound technique to separate P from NP (or NP from P/poly).
You must address the fundamental barriers:
1. Baker-Gill-Solovay Relativization Barrier (1975)
2. Razborov-Rudich Natural Proofs Barrier (1997)
3. Aaronson-Wigderson Algebrization Barrier (2008)

Provide your response in strict JSON format with the following keys:
{{
  "candidate_name": "Short descriptive title of the approach",
  "barrier_analysis": {{
    "relativization_bypass": "Exact explanation of non-relativizing ingredient (e.g. interactive proofs, local information, representation theory)",
    "natural_proofs_bypass": "Exact reason why the property is NOT natural (either not constructive or does not hold for random functions with high probability)",
    "algebrization_bypass": "Exact reason why the technique does not hold in algebraic oracles"
  }},
  "finite_toy_model": {{
    "function_name": "Target Boolean function (e.g. Parity, Clique-4, Majority)",
    "n_vars": 4,
    "claimed_size_lower_bound": 5,
    "proof_sketch": "Formal mathematical argument"
  }},
  "confidence_assessment": "Honest assessment of bottlenecks, open gaps, and potential pitfalls"
}}
This is an unverified research hypothesis. Neither a toy truth table nor this
text establishes a circuit lower bound or a barrier bypass. State gaps explicitly.
Return ONLY the raw JSON object.
"""
    return strat, prompt, 0.4


def parse_p_vs_np_response(text):
    try:
        value = parse_json(text)
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError, RecursionError):
        return {}


def verify_toy_boolean_function(toy):
    """Check only a canonical truth table, never circuit lower bounds or sketches."""
    if not isinstance(toy, dict):
        return {"valid": False, "status": "invalid_input"}
    n = toy.get("n_vars")
    if type(n) is not int or not 1 <= n <= 10:
        return {"valid": False, "status": "invalid_input", "reason": "n_vars must be an integer in 1..10"}
    name = str(toy.get("function_name", "")).strip().lower()
    if name == "parity":
        table = [i.bit_count() % 2 for i in range(1 << n)]
    elif name == "majority":
        # Strict majority, including the explicit even-n tie convention.
        table = [int(i.bit_count() > n//2) for i in range(1 << n)]
    else:
        return {"valid": False, "status": "unsupported", "proof_verified": False,
                "reason": "no verifier for this custom Boolean function"}
    return {"valid": True, "status": "canonical_truth_table_computed", "function": name,
            "n_vars": n, "truth_table": table, "truth_table_size": len(table),
            "balanced": sum(table)*2 == len(table), "proof_verified": False,
            "claimed_size_lower_bound_verified": False, "scope": "finite canonical truth table only"}


def audit_p_vs_np_discovery(data):
    """The boolean means a hypothesis is retained, never mathematically certified."""
    if not isinstance(data, dict) or not isinstance(data.get("candidate_name"), str):
        return False, "Malformed hypothesis", {}
    barriers = data.get("barrier_analysis")
    names = ("relativization_bypass", "natural_proofs_bypass", "algebrization_bypass")
    if not isinstance(barriers, dict) or any(not isinstance(barriers.get(k), str) for k in names):
        return False, "Missing textual barrier discussion", {}
    result = {"candidate_name": data["candidate_name"], "classification": "unverified_hypothesis",
              "hypothesis": data, "relativization_bypass_checked": False,
              "natural_proofs_bypass_checked": False, "algebrization_bypass_checked": False,
              "proof_verified": False, "novelty_verified": False, "citations_verified": False,
              "toy_verification": verify_toy_boolean_function(data.get("finite_toy_model", {})),
              "confidence_assessment": data.get("confidence_assessment", "")}
    return True, "Hypothesis retained; barrier arguments and lower bounds are not verified", result
