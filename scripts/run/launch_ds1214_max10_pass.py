#!/usr/bin/env python3
"""Launch 10 simultaneous deepseek-v4.1-flash:1214 full-A.M.Y agents across math, science branches, and Modo Libre."""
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

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
PORTFOLIO_ROOT = ROOT / "output" / "amy-portfolio-pass-20261209"
PASS01_DIR = PORTFOLIO_ROOT / "pass-01"
PASS02_DIR = PORTFOLIO_ROOT / "pass-02"

MODEL_NAME = "deepseek-v4.1-flash:1214"

MATH_ACTIONS = [
    "research",
    "search_literature",
    "experiment",
    "run_scientific_tool",
    "decompose_goal",
    "create_skill",
    "think_more",
    "finish_session",
]

SCIENCE_ACTIONS = [
    "research",
    "search_literature",
    "experiment",
    "run_scientific_tool",
    "decompose_goal",
    "create_skill",
    "write_paper",
    "think_more",
    "finish_session",
]

LIBRE_ACTIONS = [
    "research",
    "search_literature",
    "experiment",
    "run_script",
    "run_scientific_tool",
    "decompose_goal",
    "create_skill",
    "write_paper",
    "peer_review_paper",
    "think_more",
]

CELLS_10: list[dict] = [
    {
        "cell": "math-01-frankl",
        "parent_campaign": str(PASS02_DIR),
        "parent_cell": "frankl-03",
        "slug": "frankl-union-closed",
        "title": "Frankl Union-Closed Conjecture (DeepSeek 1214 max-think)",
        "discipline": "Combinatorics & Information Theory",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": MATH_ACTIONS,
        "tools": [
            "lean4_prove_certificate",
            "z3_prover",
            "z3_verify_theorem",
            "sympy_simplify",
            "sympy_solve_equation",
            "conjecture_engine",
            "math_repository_discovery",
        ],
        "goal": (
            "Push Frankl's Union-Closed Sets Conjecture beyond the Gilmer (2022) / Yu (2023) / "
            "Cambie c = 0.38234557... baseline inherited from pass-02: "
            "(1) optimize multi-copy (k >= 2) symmetric and asymmetric conditional-entropy / "
            "kl-divergence inequalities using mpmath.iv interval arithmetic targeting strict lower bounds > 0.3830; "
            "(2) test height h = 5 union-closed normal forms and minimal frequency obstructions via Z3/CP-SAT; "
            "and (3) formalize rigorous finite extremal/inequality lemmas in lean4_prove_certificate without sorry."
        ),
        "subgoals": [
            "Audit inherited pass-02 Frankl bounds in episodic memory and verify exact mpmath.iv entropy kernel setup.",
            "Optimize 2-copy and 3-copy asymmetric conditional-entropy coupling functions in mpmath.iv targeting c > 0.3830.",
            "Run Z3/CP-SAT structural search on height h=5 union-closed normal forms for tight local abundance obstructions.",
            "Formalize verified extremal combinatorial lemmas in lean4_prove_certificate before final synthesis.",
        ],
    },
    {
        "cell": "math-02-fuglede",
        "parent_campaign": str(PASS01_DIR),
        "parent_cell": "cell-05",
        "slug": "fuglede-r1-coven-meyerowitz",
        "title": "Fuglede R^1 & Coven-Meyerowitz (T2) (DeepSeek 1214 max-think)",
        "discipline": "Harmonic Analysis & Additive Combinatorics",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": MATH_ACTIONS,
        "tools": [
            "lean4_prove_certificate",
            "z3_prover",
            "number_theory_advanced",
            "sympy_prime_analysis",
            "sympy_simplify",
            "sequence_analyzer",
            "math_repository_discovery",
        ],
        "goal": (
            "Attack Fuglede's Spectral Set Conjecture in R^1 and Coven-Meyerowitz condition (T2) "
            "on 4-prime-factor cyclic groups Z_M (M in {210, 420, 630, 840, 900, 1260}): "
            "use CP-SAT / Z3 over cyclotomic polynomials Phi_s(x) to search non-fibered tilings "
            "A (+) B = Z_M for (T2) counterexamples OR prove exact cyclotomic divisibility / "
            "fiber-reduction obstructions verified in Python + Z3 + lean4_prove_certificate."
        ),
        "subgoals": [
            "Review pass-01 Fuglede/Coven-Meyerowitz Z_M tiling findings and set up exact cyclotomic Phi_s(x) verifier.",
            "Encode non-fibered tilings A (+) B = Z_M for M in {210, 420, 630, 840, 1260} in CP-SAT/Z3 enforcing (T1) and testing (T2).",
            "Prove cyclotomic divisibility invariants or classify non-fibered candidate structure via Z3 and symbolic algebra.",
            "Formalize verified tiling/cyclotomic finite theorem in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "math-03-apn8",
        "parent_campaign": str(PASS01_DIR),
        "parent_cell": "cell-06",
        "slug": "big-apn-n8",
        "title": "Big APN Permutation Problem n=8 (DeepSeek 1214 max-think)",
        "discipline": "Finite Fields & Cryptography",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": MATH_ACTIONS,
        "tools": [
            "lean4_prove_certificate",
            "z3_prover",
            "number_theory_advanced",
            "graph_theory",
            "conjecture_engine",
            "math_repository_discovery",
        ],
        "goal": (
            "Attack the Big APN Problem (existence of an APN permutation over F_{2^8}, n = 8): "
            "search structured non-quadratic bijections over subfield decompositions F_{2^4} x F_{2^4} "
            "(generalized butterfly / CCZ-inequivalent bivariate maps / cyclic centralizer cosets) "
            "via fast NumPy Walsh-Hadamard & DDT + CP-SAT/Z3, certifying either lower differential uniformity "
            "(du <= 4 -> 2) witnesses or complete non-existence over an explicit algebraic family in lean4_prove_certificate."
        ),
        "subgoals": [
            "Review pass-01 Big APN n=8 results and verify exact F_{2^8} DDT / Walsh nonlinearity oracle in Python.",
            "Search generalized butterfly & bivariate F_{2^4} x F_{2^4} permutations using CP-SAT/Z3 and local swaps.",
            "Certify any complete algebraic subfamily non-existence or new CCZ-inequivalent low-du witness.",
            "Formalize finite field / S-box algebraic identity or exhaustive exclusion lemma in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "math-04-kissing5d",
        "parent_campaign": str(PASS01_DIR),
        "parent_cell": "cell-09",
        "slug": "kissing-number-5d",
        "title": "5D Kissing Number tau_5 in [40,43] (DeepSeek 1214 max-think)",
        "discipline": "Discrete & Sphere-Packing Geometry",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": MATH_ACTIONS,
        "tools": [
            "lean4_prove_certificate",
            "z3_prover",
            "sympy_simplify",
            "sympy_solve_equation",
            "topology_invariants",
            "graph_theory",
            "math_repository_discovery",
        ],
        "goal": (
            "Narrow the 5-dimensional Kissing Number tau_5 in {40, 41, 42, 43} beyond pass-01: "
            "(1) test non-lattice asymmetric spherical code perturbations around D_5 (40 vectors) "
            "using exact rational/interval Gram-matrix & gradient-free search targeting 41; "
            "(2) construct explicit rational Delsarte LP / Bachoc-Vallentin three-point SDP dual "
            "certificates verifying upper bounds with zero floating-point gaps and formalize key inequalities in lean4_prove_certificate."
        ),
        "subgoals": [
            "Review pass-01 tau_5 results and build exact rational/interval D_5 Gram-matrix & kissing verifier.",
            "Compute rationalized Delsarte / three-point SDP dual certificates using SymPy/SciPy + exact rational verification.",
            "Search asymmetric non-lattice caps around D_5 with interval arithmetic stability checks for >= 41.",
            "Formalize an exact rational packing/certificate inequality in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "phys-05-grothendieck",
        "parent_campaign": str(PASS01_DIR),
        "parent_cell": "cell-03",
        "slug": "grothendieck-kg3",
        "title": "Quantum Bell Nonlocality & K_G(3) (DeepSeek 1214 max-think)",
        "discipline": "Quantum Physics & Bell Nonlocality",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": SCIENCE_ACTIONS,
        "tools": [
            "quantum_circuit",
            "quantum_energy_levels",
            "rydberg_scaling_comparison",
            "lean4_prove_certificate",
            "z3_prover",
            "sympy_simplify",
            "math_repository_discovery",
        ],
        "goal": (
            "Tighten bounds on the real 3D Grothendieck constant K_G(3) in [1.4367, 1.4546] "
            "and Bell-nonlocal quantum spin-singlet / qubit correlators on S^2: "
            "use quantum_circuit + exact Walsh-Hadamard / CP-SAT maximization of ||M||_{infty->1} "
            "on structured sign/Hadamard/icosahedral matrices (N = 8..16) paired with spherical "
            "Gram embeddings, verify ratios in mpmath.iv interval arithmetic, and formalize clean witness ratios in lean4_prove_certificate."
        ),
        "subgoals": [
            "Audit pass-01 K_G(3) witnesses and use quantum_circuit / exact spin-singlet Bell correlator checks.",
            "Optimize S^2 vector configurations and CP-SAT sign-matrix duals for N=8..16 targeting K_G(3) > 1.4367.",
            "Certify exact rational lower-bound witness matrix + local-hidden-variable classical bound in mpmath.iv.",
            "Formalize exact discrete matrix/correlation bound in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "dyn-06-kuramoto",
        "parent_campaign": str(PASS01_DIR),
        "parent_cell": "cell-01",
        "slug": "kuramoto-sync-threshold",
        "title": "Kuramoto Sync Threshold mu_c (DeepSeek 1214 max-think)",
        "discipline": "Dynamical Systems & Complex Networks",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": SCIENCE_ACTIONS,
        "tools": [
            "lean4_prove_certificate",
            "z3_prover",
            "graph_theory",
            "sympy_simplify",
            "sympy_derivative",
            "sympy_solve_equation",
            "numpy_statistics",
            "math_repository_discovery",
        ],
        "goal": (
            "Narrow the critical connectivity ratio mu_c in [0.6875, 0.75] for global Kuramoto synchronization "
            "on dense/weighted graphs: construct explicit circulant-bridge / asymmetric twin-clique graphs maximizing "
            "minimum degree ratio mu(G) that still admit a non-synchronized stable equilibrium, verify stationarity and "
            "negative-definite Jacobian spectrum rigorously via mpmath.iv interval Newton-Kantorovich + Gershgorin/Cholesky, "
            "and formalize exact rational/algebraic stability certificates in lean4_prove_certificate (NEVER mock Real in Lean)."
        ),
        "subgoals": [
            "Review pass-01 Kuramoto findings and build exact mpmath.iv Newton-Kantorovich + Jacobian eigenvalue verifier.",
            "Use graph_theory + Python search over weighted circulant/multi-clique topologies targeting non-sync stable equilibria above mu = 0.6875.",
            "Verify asymptotic global stability or linear instability via symbolic eigenvalues (sympy_derivative / sympy_solve_equation).",
            "Formalize an exact rational/trig-free algebraic graph threshold lemma in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "chem-07-quantum-ssh",
        "parent_campaign": None,
        "parent_cell": None,
        "slug": "quantum-chem-ssh-polyenes",
        "title": "Quantum Chemistry & Topological SSH Polyenes (DeepSeek 1214 max-think)",
        "discipline": "Quantum Chemistry & Condensed-Matter Materials",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.88,
        "allowed_actions": SCIENCE_ACTIONS,
        "tools": [
            "h2_rhf_certificate",
            "ssh_gap_certificate",
            "pyscf_hf_energy",
            "pyscf_dft_energy",
            "pyscf_polyene_hf_gap",
            "ssh_edge_localization_map",
            "ssh_polyene_gap_map",
            "bond_alternated_polyene_scaling",
            "huckel_polyene_scaling",
            "ase_optimize",
            "ase_thermochemistry",
            "pymatgen_structure",
            "molecular_orbital_energy",
            "bond_energy_analyzer",
            "lean4_prove_certificate",
        ],
        "goal": (
            "Bridge ab-initio quantum chemistry (PySCF RHF/DFT & ASE geometries) with exact certified "
            "topological Su-Schrieffer-Heeger (SSH) Hamiltonians on bond-alternated polyenes (C_{2n}H_{2n+2}): "
            "(1) establish exact H2 dissociation reference via h2_rhf_certificate plus pyscf_hf_energy / pyscf_dft_energy / "
            "ase_optimize; (2) map HOMO-LUMO gap scaling across chain lengths n = 2..6 via pyscf_polyene_hf_gap, "
            "huckel_polyene_scaling, bond_alternated_polyene_scaling, and ssh_polyene_gap_map; "
            "(3) certify exact rational squared spectral gaps & topological vs trivial edge localization using "
            "ssh_gap_certificate and ssh_edge_localization_map, plus prove finite-chain gap/algebraic bounds in lean4_prove_certificate."
        ),
        "subgoals": [
            "Run h2_rhf_certificate + pyscf_hf_energy + pyscf_dft_energy + ase_optimize baseline benchmarks.",
            "Measure polyene HOMO-LUMO gaps across even chain lengths using pyscf_polyene_hf_gap and huckel/bond_alternated scaling tools.",
            "Certify exact rational topological vs trivial SSH spectral gaps via ssh_gap_certificate and ssh_edge_localization_map.",
            "Synthesize quantitative PySCF-to-SSH calibration fit in Python and prove exact gap inequality in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "bio-08-crnt-genomics",
        "parent_campaign": str(PASS02_DIR),
        "parent_cell": "crnt-03",
        "slug": "crnt-groebner-acr",
        "title": "Systems Biology CRNT & Evolutionary Genomics (DeepSeek 1214 max-think)",
        "discipline": "Systems Biology, CRNT & Evolutionary Genetics",
        "continuous_mission": False,
        "temperature_reasoner": 0.45,
        "epistemic_weight": 0.85,
        "allowed_actions": SCIENCE_ACTIONS,
        "tools": [
            "population_selection_certificate",
            "dna_analyzer",
            "protein_properties",
            "two_sample_effect_power",
            "hypothesis_tester",
            "numpy_statistics",
            "z3_prover",
            "sympy_solve_equation",
            "sympy_simplify",
            "lean4_prove_certificate",
        ],
        "goal": (
            "Extend pass-02 Chemical Reaction Network Theory (Groebner bases for Absolute Concentration Robustness, "
            "multistationarity, and Hurwitz/Hopf bifurcations on phosphorylation & autocatalytic motifs) AND couple "
            "biochemical reaction/fitness regimes to exact certified diploid population selection dynamics via "
            "population_selection_certificate (underdominance bistability vs overdominance polymorphism), dna_analyzer / "
            "protein_properties biophysical invariants, statistical power checks (two_sample_effect_power), and lean4_prove_certificate."
        ),
        "subgoals": [
            "Review pass-02 crnt-03 algebraic invariants and resolve a 3-species signaling network via SymPy Groebner + Z3.",
            "Classify Hurwitz stability / Hopf bifurcation boundaries and multistationary parameter witnesses rigorously.",
            "Couple enzymatic fitness schemes to exact rational evolutionary trajectories using population_selection_certificate.",
            "Validate biophysical sequence metrics (dna_analyzer, protein_properties) and formalize ACR/fitness bounds in lean4_prove_certificate.",
        ],
    },
    {
        "cell": "libre-09-autonomo",
        "parent_campaign": None,
        "parent_cell": None,
        "slug": "autonomous-free-discovery-01",
        "title": "Modo Libre Puro — Exploracion Cientifica Autonoma (DeepSeek 1214 max-think)",
        "discipline": "Autonomous Multi-Domain Free Mode",
        "continuous_mission": True,
        "max_cycles_per_domain_mission": 8,
        "temperature_reasoner": 0.60,
        "epistemic_weight": 0.90,
        "allowed_actions": LIBRE_ACTIONS,
        "tools": None,
        "goal": (
            "Autonomous interdisciplinary scientific exploration and discovery (Modo Libre): "
            "formulate falsifiable quantitative hypotheses across mathematics, quantum/statistical physics, "
            "chemistry, condensed matter, astronomy, and biology; test them using offline Python/sandbox experiments "
            "and A.M.Y's full Atlas scientific toolset + request-bound certificates; distill reusable skills "
            "(create_skill), write rigorously grounded papers/reviews when validated, and autonomously transition "
            "into deeper cross-disciplinary missions."
        ),
        "subgoals": None,
    },
    {
        "cell": "libre-10-astro-cross",
        "parent_campaign": None,
        "parent_cell": None,
        "slug": "autonomous-astro-cross-domain-02",
        "title": "Modo Libre Interdisciplinar — Astrofisica y Puentes (DeepSeek 1214 max-think)",
        "discipline": "Autonomous Astrophysics & Cross-Science Free Mode",
        "continuous_mission": True,
        "max_cycles_per_domain_mission": 8,
        "temperature_reasoner": 0.60,
        "epistemic_weight": 0.92,
        "allowed_actions": LIBRE_ACTIONS,
        "tools": None,
        "goal": (
            "Autonomous cross-disciplinary scientific exploration starting from observational astrophysics, "
            "cosmological distance-residual comparisons, blackbody thermodynamics, and atomic Rydberg scaling "
            "(astropy_cosmology, cosmology_residual_comparison, astropy_blackbody, rydberg_scaling_comparison), "
            "freely discovering unexpected bridges into statistical hypothesis testing, quantum chemistry/materials, "
            "or formal Lean 4 / Z3 invariants, saving reusable skills and chaining autonomously into deeper missions."
        ),
        "subgoals": None,
    },
]

SPECIALIZED_CONTRACT = """A.M.Y SCIENTIFIC CAMPAIGN CONTRACT ({cell} | Model: {model} | Discipline: {discipline}):
1. ARCHITECTURE & RIGOR: You are running full A.M.Y. Ground every numerical or structural claim in real tool outputs (`run_scientific_tool`) or offline Python sandbox experiments (`experiment` with explicit `experiment_id`). NEVER fabricate numbers, citations, or `sorry` proofs.
2. EXACT TOOL SCHEMAS: Consult `## Scientific Tool Schemas` before calling `run_scientific_tool` so `tool_name`, `domain`, and `tool_input` match the exact required format (JSON, comma, semicolon, or colon).
3. MACOS SANDBOX BUDGET (`max_execution_time=240s`, `max_cpu_workers=1`, `max_memory_mb=1280`):
   - Keep `solver.parameters.num_search_workers = 1` and `max_time_in_seconds <= 180.0`.
   - Keep peak RSS well below 1,000 MB; do NOT use `subprocess`, `exec(`, `eval(`, `importlib`, or network calls in sandbox scripts. Print concise summaries (`< 4,000` chars).
4. VERIFICATION BEFORE FORMALIZATION:
   - Never redefine mock `Real` or tautological premises in Lean 4 (`lean4_prove_certificate`). Formalize exact integer, rational, finite-combinatorial, or verified algebraic inequalities.
5. RUNTIME BUDGET (`max_cycles={max_cycles}`): Call `finish_session` around cycle {finish_hint} with honest verified IDs, limitations, and unresolved gaps."""

LIBRE_CONTRACT = """A.M.Y MODO LIBRE AUTONOMO ({cell} | Model: {model}):
1. COMPLETE SCIENTIFIC AUTONOMY: You have access to ALL A.M.Y cognitive actions (including `decompose_goal`, `run_scientific_tool`, `experiment`, `search_literature`, `create_skill`, `write_paper`, `peer_review_paper`, `think_more`) and ALL verified Atlas tools across Mathematics, Physics, Astronomy, Chemistry, Materials, Biology, and Statistics (see `## Scientific Tool Schemas`).
2. EPISTEMIC INTEGRITY:
   - Never fabricate numbers, citations, or experiment IDs. Always inspect actual tool/experiment outputs before concluding.
   - Consult `## Scientific Tool Schemas` for exact `tool_input` formats (some tools expect JSON objects, others commas or semicolons).
   - When a finding is quantitatively verified by tools/experiments and literature, feel free to distill a reusable skill (`create_skill`), write a grounded paper (`write_paper` / `peer_review_paper`), and autonomously pursue surprising cross-domain leads.
3. MACOS SANDBOX (`max_execution_time=240s`, `max_cpu_workers=1`, `max_memory_mb=1280`): Keep `num_search_workers=1`, RSS < 1 GB, offline Python only, no `subprocess`."""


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

    now = time.time()
    subgoals = [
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
        for idx, text in enumerate(cell_subgoals)
    ]
    (dst_mission / "goal_stack.json").write_text(
        json.dumps({"mission_id": None, "mission_goal": "", "subgoals": subgoals}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    origin_runs = sorted(p.name for p in dst_ev.glob("run_*") if p.is_dir())
    return {
        "inherited_origin_runs": origin_runs,
        "seeded_subgoals": len(subgoals),
        "inherited_experiments_count": len([p for p in dst_exp.iterdir() if p.is_dir()]),
    }


def _init_fresh_cell(cell_dir: Path, slug: str, cell_subgoals: list[str] | None) -> dict:
    dst_mission = cell_dir / "data" / "missions" / slug
    dst_mission.mkdir(parents=True, exist_ok=True)
    for sub in (
        "data/experiments",
        "data/execution_evidence",
        "data/skill_library",
        "logs",
        "reports",
        "papers",
        "sandbox/scripts",
    ):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)

    seeded = 0
    if cell_subgoals:
        now = time.time()
        subgoals = [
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
            for idx, text in enumerate(cell_subgoals)
        ]
        (dst_mission / "goal_stack.json").write_text(
            json.dumps({"mission_id": None, "mission_goal": "", "subgoals": subgoals}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        seeded = len(subgoals)

    return {
        "inherited_origin_runs": [],
        "seeded_subgoals": seeded,
        "inherited_experiments_count": 0,
    }


def prepare_campaign(campaign_dir: Path, *, max_cycles: int, cells_filter: list[str] | None) -> dict:
    campaign_dir = campaign_dir.resolve()
    campaign_dir.mkdir(parents=True, exist_ok=False)

    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    parent_audits: dict[str, dict[str, dict]] = {}
    for pdir in (PASS01_DIR, PASS02_DIR):
        aud_path = pdir / "sha256_manifest_and_audit.json"
        if aud_path.is_file():
            aud = json.loads(aud_path.read_text(encoding="utf-8"))
            parent_audits[str(pdir.resolve())] = {c["cell"]: c for c in aud.get("cells", [])}

    selected = [s for s in CELLS_10 if not cells_filter or s["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")

    manifest_cells = []
    for spec in selected:
        cell = spec["cell"]
        slug = spec["slug"]
        cell_dir = campaign_dir / cell
        cell_dir.mkdir(parents=True, exist_ok=False)

        parent_campaign = spec.get("parent_campaign")
        parent_cell = spec.get("parent_cell")
        parent_root_sha256 = None

        if parent_campaign and parent_cell:
            parent_dir = Path(parent_campaign).resolve()
            parent_info = (parent_audits.get(str(parent_dir)) or {}).get(parent_cell) or {}
            parent_root_sha256 = (parent_info.get("evidence") or {}).get("root_sha256")
            inherited = _copy_parent_state(parent_dir / parent_cell, cell_dir, slug, spec.get("subgoals") or [])
        else:
            inherited = _init_fresh_cell(cell_dir, slug, spec.get("subgoals"))

        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {
            "goal": spec["goal"],
            "description": spec["title"],
            "urgency": "high",
        }
        cfg["llm"].update(
            {
                "provider": "ollama_cloud",
                "base_url": "https://ollama.com/api",
                "max_concurrency": 1,
                "total_timeout": 600,
                "read_timeout": 600,
                "tool_observation_mode": "certified_summary",
                "experiment_receipt_context": True,
            }
        )
        cfg["llm"]["reasoner"] = {
            "model": MODEL_NAME,
            "temperature": spec["temperature_reasoner"],
            "max_tokens": 131072,
            "recovery_max_tokens": 32768,
            "code_gen_max_tokens": 16384,
            "num_ctx": 1048576,
            "think": "max",
        }
        cfg["llm"]["fast"] = {
            "model": MODEL_NAME,
            "temperature": 0.35,
            "max_tokens": 32768,
            "num_ctx": 1048576,
            "think": "max",
        }
        cfg["llm"]["reflection"] = {
            "max_tokens": 65536,
            "think": "max",
        }
        cfg["atlas"] = {
            "model": MODEL_NAME,
            "peer_review_timeout_seconds": 180,
        }

        contract = (
            LIBRE_CONTRACT.format(cell=cell, model=MODEL_NAME)
            if spec["continuous_mission"]
            else SPECIALIZED_CONTRACT.format(
                cell=cell,
                model=MODEL_NAME,
                discipline=spec["discipline"],
                max_cycles=max_cycles,
                finish_hint=max(1, max_cycles - 2),
            )
        )

        hb_cfg = {
            "cell_id": cell,
            "inject_scientific_tool_schemas": True,
            "stagnation_pivot_cycles": 4,
            "max_cycles": max_cycles,
            "base_interval_seconds": 1,
            "focused_interval_seconds": 1,
            "idle_interval_seconds": 2,
            "max_cycles_before_reflection": 5,
            "memory_checkpoint_interval": 5,
            "continuous_mission": spec["continuous_mission"],
            "require_tool_certificate": False,
            "require_session_synthesis_validation": False,
            "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24,
            "experiment_receipt_projection": "legacy",
            "allowed_actions": spec["allowed_actions"],
            "operating_contract": contract,
        }
        if spec.get("max_cycles_per_domain_mission"):
            hb_cfg["max_cycles_per_domain_mission"] = spec["max_cycles_per_domain_mission"]
        # CRITICAL: only set allowed_scientific_tools when a list is specified;
        # omitting it opens all verified Atlas tools in Modo Libre.
        if isinstance(spec.get("tools"), list):
            hb_cfg["allowed_scientific_tools"] = spec["tools"]
        cfg["heartbeat"] = hb_cfg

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
            "max_papers_per_search": 8,
            "sources": ["arxiv", "pubmed", "semantic_scholar"],
            "download_pdfs": False,
        }
        cfg["curiosity"] = {
            "epistemic_weight": spec["epistemic_weight"],
            "surprise_threshold": 0.45,
            "novelty_decay": 0.95,
        }
        cfg["communication"] = {
            "method": "file",
            "breakthrough_threshold": 0.55,
            "report_path": "./reports/",
            "max_reports_per_day": 10,
        }
        cfg["sandbox"] = {
            "enabled": True,
            "use_docker": False,
            "require_isolation": False,
            "allow_network": False,
            "allow_subprocess": False,
            "max_execution_time": 240,
            "max_cpu_workers": 1,
            "max_memory_mb": 1280,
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
                "cell": cell,
                "parent_campaign": parent_campaign,
                "parent_cell": parent_cell,
                "parent_root_sha256": parent_root_sha256,
                "slug": slug,
                "title": spec["title"],
                "discipline": spec["discipline"],
                "continuous_mission": spec["continuous_mission"],
                "model": MODEL_NAME,
                "think_reasoner": "max",
                "think_reflection": "max",
                "num_ctx": 1048576,
                "max_tokens_reasoner": 131072,
                "cell_dir": str(cell_dir),
                "config_path": str(cfg_path),
                "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
                "max_cycles": max_cycles,
                "tools": spec["tools"],
                "inherited": inherited,
            }
        )

    plan = {
        "schema": "amy.ds1214_max10_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "model": MODEL_NAME,
        "think": "max",
        "num_ctx": 1048576,
        "max_tokens_reasoner": 131072,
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
        "schema": "amy.ds1214_max10_pass.run.v1",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "wall_timeout_seconds": wall_timeout_s,
        "grace_seconds": grace_s,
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
            "parent_cell": cell_info.get("parent_cell"),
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

    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    state["status"] = "completed"
    (campaign_dir / "campaign_run.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-dir", required=True, type=Path)
    parser.add_argument("--max-cycles", type=int, default=22)
    parser.add_argument("--wall-timeout", type=int, default=2700)
    parser.add_argument("--grace-seconds", type=int, default=320)
    parser.add_argument("--cells", nargs="*", default=None)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()

    if not args.campaign_dir.exists():
        plan = prepare_campaign(args.campaign_dir, max_cycles=args.max_cycles, cells_filter=args.cells)
        print(
            f"Prepared {len(plan['cells'])} cells in {args.campaign_dir} "
            f"(model={MODEL_NAME}, think=max, num_ctx=1048576, max_tokens=131072)",
            flush=True,
        )
    if args.prepare_only:
        return 0

    state = asyncio.run(
        run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds)
    )
    print(json.dumps({"status": state["status"], "cells": state["cells"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
