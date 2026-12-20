#!/usr/bin/env python3
"""Fork pass-03-shannon states, pre-seed shared SOTA FrontierBoard, and launch 6 coordinated kimi-k3.1-pro agents."""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.frontier_board import FrontierBoard  # noqa: E402
from core.sota_seeds.shannon_c7_sota import (  # noqa: E402
    POLAK_SCHRIJVER_367,
    SHANNON_C7_SOTA_BASELINES,
    YU_GAO_M40,
    YU_GAO_PAIRS,
    YU_GAO_PH,
    YU_GAO_PV,
    YU_GAO_SOTA_RATE,
    YU_GAO_X,
    verify_c7_independent_set,
    verify_yu_gao_gadget,
)

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
DEFAULT_PARENT_DIR = ROOT / "output" / "amy-portfolio-pass-20261209" / "pass-03-shannon"

SHANNON_TOOLS = [
    "lean4_prove_certificate",
    "math_repository_discovery",
    "graph_theory",
    "conjecture_engine",
    "sequence_analyzer",
]

SOTA_CELLS: list[dict] = [
    {
        "cell": "sota-01",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 1 (Optimize Yu Gao Auxiliary Set X & Transversals on Polak-Schrijver I0): "
            "Current world record (Yu Gao July 2026, arXiv:2607.27869) is Theta(C_7) >= 3.258789153908691016... "
            "using POLAK_SCHRIJVER_367 I0 and base gadget (a=367, t=8, s=367, o=321, h=26, v=20). "
            "Import `from core.sota_seeds.shannon_c7_sota import POLAK_SCHRIJVER_367, YU_GAO_PAIRS, "
            "verify_yu_gao_gadget, eval_yu_gao_dp`. On I0, enumerate ALL valid independent complementary "
            "transversals (J0, J1) across the 8 private pairs (<=128 valid), sweep automorphisms T in D_7 wr S_5 "
            "and use OR-Tools CP-SAT (num_search_workers=1) + LNS to find an independent auxiliary set X maximizing "
            "eval_yu_gao_dp(367, 8, |X|, o)['best_rate'] — e.g. s=367 with o >= 322 immediately BEATS THE WORLD RECORD! "
            "Verify every candidate locally, write breakthroughs to frontier_candidate.json, and record exhausted subfamilies to frontier_dead_end.json."
        ),
        "subgoals": [
            "Load POLAK_SCHRIJVER_367 and YU_GAO_PAIRS; enumerate all valid independent complementary transversal partitions (PH, PV) on the 8 private pairs.",
            "Formulate exact CP-SAT MWIS (num_search_workers=1) maximizing lexicographically (1000*|X| + |O|) or (|O| at |X|=367) over C_7^5 \\ (N(PH) intersect N(PV)).",
            "Run LNS / automorphism-guided CP-SAT around YU_GAO_X across top transversal partitions targeting (s=367, o>=322) or any (s, o) beating 3.2587891539.",
            "Publish any gadget beating 3.2587891539 to frontier_candidate.json and certify in Lean 4 only upon SOTA advance.",
        ],
    },
    {
        "cell": "sota-02",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 2 (Perturb Polak-Schrijver I0 -> 368-Set OR 367'-Set with t >= 9 Private Pairs): "
            "Seed DIRECTLY from `POLAK_SCHRIJVER_367` (`core.sota_seeds.shannon_c7_sota`) — NOT 330/343! "
            "Note `polak_schrijver_I0_private_pairs` dead-end: I0 itself has only 8 private pairs total. "
            "Use targeted OR-Tools CP-SAT Ruin-and-Recreate (r=6..50 vertices around low-slack / private-pair clusters, "
            "num_search_workers=1) with two explicit objectives: (a) find a 368-vertex independent set in C_7^5 "
            "(beating Polak-Schrijver 2018!), OR (b) find an alternative 367-vertex set I0' with t >= 9 private pairs "
            "(or higher optimal o via Yu Gao gadget optimization!). Write verified improvements to frontier_candidate.json."
        ),
        "subgoals": [
            "Analyze conflict neighborhood & private-pair degree profile of POLAK_SCHRIJVER_367 in Z_7^5.",
            "Run targeted CP-SAT Ruin-and-Recreate (r=8..45, num_search_workers=1) searching directly for size >= 368 in C_7^5.",
            "Search for 367-sets I0' near POLAK_SCHRIJVER_367 maximizing count of private-pair centers t >= 9 and evaluate their Yu Gao gadget rate via eval_yu_gao_dp.",
            "Publish verified >= 368 witnesses or > 3.2587891539 gadgets to frontier_candidate.json.",
        ],
    },
    {
        "cell": "sota-03",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 3 (Generalized Circular & Circulant Homomorphisms Beyond C_{108,382}^5 for >=368 or t>=9): "
            "Polak-Schrijver (2018) projected {t*(1,7,7^2,7^3,7^4) mod 382} in C_{108,382}^5 + (40,123,40,123,40), "
            "cropped 327 non-conflicting words, and added 40 vertices via exact MWIS on the 71-vertex residual graph to hit 367. "
            "Systematically generalize this: sweep n in 368..650 and multipliers q=(q1,q2,q3,q4), generalized threshold/floor "
            "projections, and two-orbit / affine union quotients in Z_n^5 -> Z_7^5, extract maximal independent core M, "
            "and solve EXACT residual MWIS via CP-SAT (num_search_workers=1) targeting |R| >= 368 or alternative 367-sets with t>=9 private pairs."
        ),
        "subgoals": [
            "Reproduce Polak-Schrijver C_{108,382}^5 -> |M|=327 -> +40 = 367 exact pipeline in <5s as positive control.",
            "Sweep generalized circular codes {t*(1,q1,q2,q3,q4) mod n} for n in 368..600 maximizing ratio n/k >= 7/2 - eps with tuned shift/rounding projections.",
            "For top cores M (size >= 315 with compact residual free graph), solve exact residual CP-SAT (num_search_workers=1) targeting |R| >= 368 or t >= 9.",
            "Publish verified >= 368 witnesses or high-rate gadgets to frontier_candidate.json and record exhausted regimes to frontier_dead_end.json.",
        ],
    },
    {
        "cell": "sota-04",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 4 (Heterogeneous / Multi-Transversal Gadgets & Direct C_7^6 / C_7^10 Non-Product Breakthrough): "
            "Start from Yu Gao's verified 5D base gadget (POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, YU_GAO_X -> M_2=134,753, M_40 in C_7^200). "
            "Explore three higher-order directions strictly beyond symmetric product DP: "
            "(a) Heterogeneous composition of distinct auxiliary sets X_A != X_B or generalized k-partite / 3-state private-pair gadgets; "
            "(b) 10D patching on Yu Gao's explicit 134,753-vertex I_{12} set in C_7^10 (or 15D I_{123}) checking for extra addable vertices or private pairs in higher dimensions; "
            "(c) Search C_7^6 directly around 367*3 + orbit extensions or 108*11+ perturbations for size >= 1199 (rate > 3.2588!)."
        ),
        "subgoals": [
            "Reconstruct Yu Gao's explicit 10D I_{12} (134,753 vertices) and verify private-pair structure vs M_40 DP.",
            "Test heterogeneous auxiliary sets X_A != X_B and generalized multi-color private gadgets for a strictly stronger recurrence.",
            "Test localized patching / free-vertex scans around tensor lifts in C_7^6 (targeting > 1198) and C_7^10 (targeting excess over M_2=134,753).",
            "Publish any verified improvement strictly above 3.2587891539 to frontier_candidate.json.",
        ],
    },
    {
        "cell": "sota-05",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 5 (Reconstruct & Beat alpha(C_7^4) >= 108, Search 4D Gadgets, Tighten Upper Bound < 115): "
            "Published SOTA in C_7^4 is lower bound 108 (Vesel-Zerovnik 2002) and upper bound 115 (Baumert). "
            "Pass-03 achieved 106 and CP-SAT bound 137. Seed from the verified 106-set AND sweep circular-graph projections C_{k,n}^4 -> C_7^4, "
            "LNS + Tabu/SA with CP-SAT (num_search_workers=1) to hit 108 or 109+ (109 beats 2002 SOTA!). "
            "For any 108+ set, test Yu Gao private pairs + auxiliary set X in C_7^4 and evaluate heterogeneous product with Yu Gao's 5D gadget via Lemma 2.3! "
            "Also test exact symmetry-broken CP-SAT cuts to tighten the C_7^4 upper bound strictly below 115."
        ),
        "subgoals": [
            "Sweep circular projections C_{k,n}^4 -> C_7^4 plus LNS/ILS+CP-SAT from 106 to reconstruct 108 and target >= 109.",
            "Measure private pairs & auxiliary sets on best >=108 C_7^4 code; test cross-dimension 4D+5D gadget composition against 3.2587891539.",
            "Push symmetry-broken exact CP-SAT / box+odd-hole upper bound on alpha(C_7^4) strictly below 137 toward <= 114.",
            "Publish verified >= 108 witness to frontier_candidate.json and certify >=108 or <115 bound in Lean 4.",
        ],
    },
    {
        "cell": "sota-06",
        "parent_cell": "shannon-deep-01",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "SOTA ATTACK VECTOR 6 (Close Exact alpha(C_7^3)=33 with Exported Verified DRAT + Lean 4 Yu Gao Product Lemma): "
            "Do TWO high-value formal/exact tasks (do NOT duplicate sub-SOTA witness proofs): "
            "Task A: Export an UNSAT DRAT proof from Cadical195 for size-34 in C_7^3 (under verified D_7 wr S_3 symmetry reduction), "
            "write a completely independent Python DRAT/RUP checker verifying EVERY clause derivation to the empty clause `[]`, "
            "re-confirm with a second SAT solver (Glucose42/MapleChrono), and audit the exact symmetry-reduction completeness (`0` missed cases). "
            "Task B: Formalize Yu Gao's abstract Product Lemma (Lemma 2.3 of arXiv:2607.27869) in Lean 4 (arbitrary finite graphs G1, G2, arbitrary valid gadgets -> I_{12} independent & valid gadget)."
        ),
        "subgoals": [
            "Verify exact D_7 wr S_3 symmetry-breaking orbit cover completeness for size-34 in C_7^3 with independent enumeration test.",
            "Export Cadical195 DRAT proofs for all UNSAT orbit cases and verify every RUP/RAT step down to empty clause in an independent Python DRAT checker.",
            "Reproduce all UNSAT orbit cases independently using a second pysat solver (Glucose42/MapleChrono) and cross-check.",
            "Formalize Yu Gao Product Lemma (abstract graph gadget independence & recurrence) cleanly in Lean 4 with zero sorry and zero axioms.",
        ],
    },
]

SOTA_CONTRACT = """SOTA-SEEDED COORDINATED CAMPAIGN CONTRACT ({cell} | Model: {model} | Parent: {parent_cell}):
1. You have a LIVE SHARED FRONTIER BOARD (`Shared Verified Frontier Board & SOTA Baselines` in your prompt) seeded at July 2026 published world records: C_7^3=33, C_7^4>=108 (<=115), C_7^5>=367 (<=401), and Yu Gao July 2026 capacity rate Theta(C_7) >= 3.258789153908691016 (from base gadget (367,8,367,321,26,20), M_40 in C_7^200).
2. SOTA VERIFICATION MODULES ARE AVAILABLE IN SANDBOX PYTHON:
   `from core.sota_seeds.shannon_c7_sota import POLAK_SCHRIJVER_367, POLAK_SCHRIJVER_367_FLAT, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, YU_GAO_X, verify_c7_independent_set, verify_yu_gao_gadget, eval_yu_gao_dp`
3. HOST-VERIFIED FRONTIER BOARD PUBLISHING: When an experiment finds a candidate C_7^d independent set or Yu Gao gadget, write it to `frontier_candidate.json` in your working directory (JSON object or list):
   - `{{"candidate_type": "c7_independent_set", "dim": 5, "vertices": [...]}}`
   - `{{"candidate_type": "yu_gao_gadget", "dim": 5, "I": [...], "pairs": [...], "PH": [...], "PV": [...], "X": [...]}}`
   The host verifies it independently and updates the shared FrontierBoard for ALL 6 cells (invalid candidates are rejected!). Also write exhausted dead-ends to `frontier_dead_end.json` (`{{"family": "...", "reason": "..."}}`).
4. DO NOT CELEBRATE SUB-SOTA NUMBERS OR REPEAT DEAD ENDS: Check the shared FrontierBoard before every step. Anything < 108 in C_7^4, < 367 in C_7^5, or rate-neutral (like 343^2=117649) is `BELOW_SOTA_REPRODUCTION` / `RATE_NEUTRAL_PRODUCT`, NOT a breakthrough.
5. CRITICAL macOS RULES FOR SANDBOX (`max_execution_time=360s`, `max_memory_mb=2560` with active RSS watchdog!):
   - For OR-Tools CP-SAT ALWAYS set `solver.parameters.num_search_workers = 1` (POSIX `RLIMIT_CPU=365s` sums across all threads!).
   - Keep memory comfortably under 2,000 MB (avoid huge dense pairwise edge matrices if size > 5,000; use box-cliques / lazy conflict checks / compact arrays).
   - Do NOT call `subprocess`, `exec(`, `eval(`, `importlib`, or read `blobs/*.bin`. Print `< 4,000` chars to stdout.
6. STRICT LEAN 4 BUDGET RULE: Do NOT waste Lean 4 calls on sub-SOTA witnesses! Only call `lean4_prove_certificate` (max 32,768 chars, non-vacuous, zero sorry/axioms) to certify a `SOTA_MATCH` / `NEW_SOTA_ADVANCE`, Yu Gao's Product Lemma, or exactness / tighter upper-bound proofs.
7. Budget (36 cycles, wall timeout 7,200s): Pivot immediately if you receive `MANDATORY STRATEGY PIVOT` or stall for 5 cycles. Call `finish_session` around cycles 34-36 (or upon achieving a verified SOTA breakthrough)."""


def _seed_frontier_board(campaign_dir: Path) -> dict:
    board = FrontierBoard(campaign_dir / "frontier_board.json", sota_baselines=SHANNON_C7_SOTA_BASELINES)
    v367 = verify_c7_independent_set(POLAK_SCHRIJVER_367, 5)
    assert v367["valid"] and v367["size"] == 367
    g_yg = verify_yu_gao_gadget(POLAK_SCHRIJVER_367, YU_GAO_PAIRS, YU_GAO_PH, YU_GAO_PV, YU_GAO_X, dim=5, max_k=45)
    assert g_yg["valid"] and int(g_yg["best_M"]) == YU_GAO_M40

    board.record_verified_result(
        target="C_7^4",
        value=106,
        kind="lower_bound",
        cell="pass-03/shannon-deep-01",
        experiment_id="mathematics_lean4_prove_certificate_20261209_230429",
        verifier="pass-03_lean4+python",
        verified_independently=True,
        lean_experiment_id="mathematics_lean4_prove_certificate_20261209_230429",
        rate=106 ** 0.25,
        notes="Verified in pass-03; 2 below Vesel-Zerovnik 2002 SOTA (108).",
    )
    board.record_verified_result(
        target="C_7^5",
        value=367,
        kind="lower_bound",
        cell="sota_seed:polak_schrijver_2018",
        experiment_id="arXiv:1808.07438",
        verifier="host_c7_independent_verifier",
        verified_independently=True,
        witness_sha256=v367["sha256"],
        rate=v367["rate"],
        notes="Polak & Schrijver (2018) 367-word seed in core.sota_seeds.shannon_c7_sota.",
    )
    board.record_verified_result(
        target="capacity_rate",
        value=YU_GAO_SOTA_RATE,
        kind="lower_bound",
        cell="sota_seed:yu_gao_2026",
        experiment_id="arXiv:2607.27869",
        verifier="host_yu_gao_gadget_verifier",
        verified_independently=True,
        witness_sha256=g_yg["sha256"],
        rate=YU_GAO_SOTA_RATE,
        notes="Yu Gao (July 2026) M_40 in C_7^200 from base gadget (367,8,367,321,26,20).",
    )
    board.record_dead_end(
        family="mod7_linear_k5",
        reason="Modular linear GF(7) subspaces in Z_7^5 hit hard ceiling 7^3=343 < SOTA 367 (verified in pass-03).",
        cell="pass-03/shannon-deep-05",
        experiment_id="mathematics_lean4_prove_certificate_20261209_233152",
    )
    board.record_dead_end(
        family="product_343_sq_c7_10",
        reason="Tensor product 343^2=117649 is rate-neutral (3.21409585); only >134753 / rate >3.2587891539 advances SOTA.",
        cell="pass-03/shannon-deep-05",
        experiment_id="mathematics_lean4_prove_certificate_20261209_233548",
    )
    board.record_dead_end(
        family="polak_schrijver_I0_private_pairs",
        reason="Exact search shows POLAK_SCHRIJVER_367 has only 8 private pairs total; t>=9 requires modifying I0.",
        cell="host_pre_audit",
        experiment_id="core.sota_seeds.shannon_c7_sota",
    )
    return board.snapshot()


def _copy_parent_state(parent_dir: Path, cell_dir: Path, slug: str, cell_subgoals: list[str]) -> dict:
    src_mission = parent_dir / "data" / "missions" / slug
    dst_mission = cell_dir / "data" / "missions" / slug
    dst_mission.parent.mkdir(parents=True, exist_ok=True)
    if src_mission.exists():
        shutil.copytree(src_mission, dst_mission)
    else:
        dst_mission.mkdir(parents=True, exist_ok=True)

    src_exp = parent_dir / "data" / "experiments"
    dst_exp = cell_dir / "data" / "experiments"
    if src_exp.exists():
        shutil.copytree(src_exp, dst_exp)
    else:
        dst_exp.mkdir(parents=True, exist_ok=True)

    src_ev = parent_dir / "data" / "execution_evidence"
    dst_ev = cell_dir / "data" / "execution_evidence"
    if src_ev.exists():
        shutil.copytree(src_ev, dst_ev)
    else:
        dst_ev.mkdir(parents=True, exist_ok=True)

    src_skills = parent_dir / "data" / "skill_library"
    dst_skills = cell_dir / "data" / "skill_library"
    if src_skills.exists():
        shutil.copytree(src_skills, dst_skills)
    else:
        dst_skills.mkdir(parents=True, exist_ok=True)

    for sub in ("logs", "reports", "papers", "sandbox/scripts"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)

    subgoals = []
    now = time.time()
    for idx, text in enumerate(cell_subgoals):
        subgoals.append(
            {
                "id": uuid.uuid4().hex[:8],
                "description": str(text).strip(),
                "parent_id": None,
                "status": "active",
                "priority": round(max(0.55, 0.95 - 0.05 * idx), 2),
                "created_at": now,
                "completed_at": None,
                "retired_at": None,
                "retirement_reason": "",
                "depth": 1,
                "result": "",
                "attempts": 0,
                "max_attempts": 8,
            }
        )
    gs_path = dst_mission / "goal_stack.json"
    gs_path.write_text(
        json.dumps({"mission_id": None, "mission_goal": "", "subgoals": subgoals}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    origin_runs = sorted(p.name for p in dst_ev.glob("run_*") if p.is_dir())
    return {
        "inherited_origin_runs": origin_runs,
        "seeded_subgoals": len(subgoals),
        "inherited_experiments_count": len([p for p in dst_exp.iterdir() if p.is_dir()]),
    }


def prepare_campaign(parent_dir: Path, campaign_dir: Path, *, max_cycles: int, cells_filter: list[str] | None) -> dict:
    parent_dir = parent_dir.resolve()
    campaign_dir = campaign_dir.resolve()
    campaign_dir.mkdir(parents=True, exist_ok=False)

    audit_path = parent_dir / "sha256_manifest_and_audit.json"
    parent_audit = json.loads(audit_path.read_text(encoding="utf-8"))
    by_parent = {c["cell"]: c for c in parent_audit["cells"]}
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))

    board_snap = _seed_frontier_board(campaign_dir)
    frontier_board_path = str(campaign_dir / "frontier_board.json")

    selected = [s for s in SOTA_CELLS if not cells_filter or s["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")

    manifest_cells = []
    for spec in selected:
        parent_id = spec["parent_cell"]
        parent_info = by_parent[parent_id]
        parent_cell_dir = parent_dir / parent_id
        slug = parent_info["slug"]

        cell_dir = campaign_dir / spec["cell"]
        cell_dir.mkdir(parents=True, exist_ok=False)
        inherited = _copy_parent_state(parent_cell_dir, cell_dir, slug, spec["subgoals"])

        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {
            "goal": spec["goal"],
            "description": f"[{spec['cell']} | {spec['model']}] SOTA-seeded {spec['problem']} (cont. {parent_id})",
            "urgency": "high",
        }
        cfg["llm"].update(
            {
                "provider": "ollama_cloud",
                "base_url": "https://ollama.com/api",
                "max_concurrency": 1,
                "total_timeout": 480,
                "read_timeout": 480,
                "tool_observation_mode": "certified_summary",
                "experiment_receipt_context": True,
            }
        )
        cfg["llm"]["reasoner"] = {
            "model": spec["model"],
            "temperature": 0.4,
            "max_tokens": spec["max_tokens_reasoner"],
            "recovery_max_tokens": 16384,
            "num_ctx": 131072,
            "think": spec["think_reasoner"],
        }
        cfg["llm"]["fast"] = {
            "model": spec["model"],
            "temperature": 0.2,
            "max_tokens": 6144,
            "num_ctx": 65536,
            "think": False,
        }
        cfg["llm"]["reflection"] = {
            "max_tokens": 12288,
            "think": False,
        }
        cfg["atlas"] = {
            "model": spec["model"],
            "peer_review_timeout_seconds": 150,
        }
        cfg["heartbeat"] = {
            "cell_id": spec["cell"],
            "frontier_board_path": frontier_board_path,
            "sota_baselines": SHANNON_C7_SOTA_BASELINES,
            "stagnation_pivot_cycles": 5,
            "max_cycles": max_cycles,
            "base_interval_seconds": 1,
            "focused_interval_seconds": 1,
            "idle_interval_seconds": 2,
            "max_cycles_before_reflection": 6,
            "memory_checkpoint_interval": 6,
            "continuous_mission": False,
            "require_tool_certificate": False,
            "require_session_synthesis_validation": False,
            "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24,
            "experiment_receipt_projection": "legacy",
            "allowed_actions": [
                "research",
                "search_literature",
                "experiment",
                "run_scientific_tool",
                "decompose_goal",
                "create_skill",
                "think_more",
                "finish_session",
            ],
            "allowed_scientific_tools": spec["tools"],
            "operating_contract": SOTA_CONTRACT.format(
                cell=spec["cell"],
                model=spec["model"],
                parent_cell=parent_id,
            ),
        }
        cfg["evidence"] = {
            "enabled": True,
            "root": "./data/execution_evidence",
            "provenance_per_run": False,
        }
        cfg["memory"].update(
            {
                "namespace_by_mission": True,
                "mission_namespace": slug,
                "mission_memory_root": "./data/missions",
                "vector_db_path": "./data/chromadb",
                "knowledge_graph_path": "./data/knowledge_graph.json",
                "episodic_log_path": "./data/episodic_memory.jsonl",
                "max_episodic_before_consolidation": 1000,
                "belief_confidence_threshold": 0.3,
            }
        )
        cfg["skills"] = {
            "library_path": "./data/skill_library",
            "max_retrieval": 5,
            "use_embedding_recall": False,
        }
        cfg["research"] = {
            "max_papers_per_search": 6,
            "sources": ["arxiv", "semantic_scholar"],
            "download_pdfs": False,
        }
        cfg["communication"] = {
            "method": "file",
            "breakthrough_threshold": 0.6,
            "report_path": "./reports/",
            "max_reports_per_day": 5,
        }
        cfg["sandbox"] = {
            "enabled": True,
            "use_docker": False,
            "require_isolation": False,
            "allow_network": False,
            "allow_subprocess": False,
            "max_execution_time": 360,
            "max_memory_mb": 2560,
            "allowed_languages": ["python"],
        }
        cfg["logging"] = {
            "level": "INFO",
            "thought_log_path": "./logs/stream_of_consciousness.jsonl",
            "action_log_path": "./logs/actions.jsonl",
        }

        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        cfg_path = cell_dir / "config.yaml"
        cfg_path.write_bytes(cfg_bytes)
        manifest_cells.append(
            {
                "cell": spec["cell"],
                "parent_cell": parent_id,
                "parent_root_sha256": (parent_info.get("evidence") or {}).get("root_sha256"),
                "slug": slug,
                "title": f"{spec['problem']} ({spec['cell']} | SOTA-seeded)",
                "discipline": spec["problem"],
                "model": spec["model"],
                "think_reasoner": spec["think_reasoner"],
                "cell_dir": str(cell_dir),
                "config_path": str(cfg_path),
                "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
                "max_cycles": max_cycles,
                "tools": spec["tools"],
                "inherited": inherited,
            }
        )

    plan = {
        "schema": "amy.sota_coordinated_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "parent_campaign_dir": str(parent_dir),
        "frontier_board_path": frontier_board_path,
        "frontier_board_initial_records": list((board_snap.get("verified_records") or {}).keys()),
        "max_cycles": max_cycles,
        "cells": manifest_cells,
    }
    (campaign_dir / "campaign_plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return plan


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    if (campaign_dir / "campaign_run.json").exists():
        raise FileExistsError("Campaign already started in this directory")

    base_env = dict(os.environ)
    base_env.update(
        {
            "PYTHONPATH": str(ROOT),
            "AMY_MAX_CONCURRENT_LLM_CALLS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )

    state = {
        "schema": "amy.sota_coordinated_pass.run.v1",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "wall_timeout_seconds": wall_timeout_s,
        "status": "running",
        "cells": {},
    }
    children = []
    for cell_info in plan["cells"]:
        cell = cell_info["cell"]
        cell_dir = Path(cell_info["cell_dir"])
        log_file = (cell_dir / "amy_stdout.log").open("wb")
        proc = await asyncio.create_subprocess_exec(
            str(VENV_PYTHON),
            "-B",
            str(AMY_ENTRY),
            "--config",
            str(cell_info["config_path"]),
            cwd=str(cell_dir),
            env=base_env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        log_file.close()
        children.append((cell, proc))
        state["cells"][cell] = {
            "pid": proc.pid,
            "model": cell_info["model"],
            "parent_cell": cell_info["parent_cell"],
            "slug": cell_info["slug"],
            "exit_code": None,
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "finished_utc": None,
        }
    (campaign_dir / "campaign_run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    async def wait_one(cell: str, proc) -> None:
        rc = await proc.wait()
        state["cells"][cell]["exit_code"] = rc
        state["cells"][cell]["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (campaign_dir / "campaign_run.json").write_text(
            json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%SZ')}] {cell} exited rc={rc}", flush=True)

    try:
        await asyncio.wait_for(
            asyncio.gather(*(wait_one(cell, proc) for cell, proc in children)),
            timeout=wall_timeout_s,
        )
    except asyncio.TimeoutError:
        state["timeout_triggered"] = True
        for _, proc in children:
            if proc.returncode is None:
                proc.send_signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(
                asyncio.gather(*(wait_one(c, p) for c, p in children if p.returncode is None)),
                timeout=grace_s,
            )
        except asyncio.TimeoutError:
            for _, proc in children:
                if proc.returncode is None:
                    proc.kill()
            await asyncio.gather(*(p.wait() for _, p in children))

    for cell, proc in children:
        state["cells"][cell]["exit_code"] = proc.returncode
        if state["cells"][cell]["finished_utc"] is None:
            state["cells"][cell]["finished_utc"] = datetime.now(timezone.utc).isoformat()

    state["status"] = "finished"
    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    (campaign_dir / "campaign_run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--parent-dir", type=Path, default=DEFAULT_PARENT_DIR)
    p_prep.add_argument("--campaign-dir", required=True, type=Path)
    p_prep.add_argument("--max-cycles", type=int, default=36)
    p_prep.add_argument("--cells", default=None)

    p_run = sub.add_parser("run")
    p_run.add_argument("--campaign-dir", required=True, type=Path)
    p_run.add_argument("--wall-timeout", type=int, default=7200)
    p_run.add_argument("--grace-seconds", type=int, default=180)

    args = parser.parse_args()
    if args.cmd == "prepare":
        cells = [c.strip() for c in args.cells.split(",") if c.strip()] if args.cells else None
        plan = prepare_campaign(
            args.parent_dir, args.campaign_dir, max_cycles=args.max_cycles, cells_filter=cells
        )
        print(json.dumps({"prepared": str(args.campaign_dir), "cells": [c["cell"] for c in plan["cells"]]}))
        return 0

    state = asyncio.run(
        run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds)
    )
    failed = [c for c, info in state["cells"].items() if info["exit_code"] != 0]
    print(json.dumps({"status": state["status"], "failed_cells": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
