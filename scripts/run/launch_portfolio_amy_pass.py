#!/usr/bin/env python3
"""Prepare and launch 10 isolated native A.M.Y (`amy.py --config`) portfolio cells."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import yaml

ROOT = Path(__file__).resolve().parents[2]
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"

PORTFOLIO_MISSIONS: list[dict] = [
    {
        "cell": "cell-01",
        "slug": "kuramoto-sync-threshold",
        "discipline": "Dynamical Systems / Neuroscience / Power Grids",
        "title": "Kuramoto Global Synchronization Threshold mu_c in [11/16, 0.75]",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "graph_theory",
            "calculus_engine",
            "symbolic_calculus",
            "sympy_solve_equation",
        ],
        "goal": (
            "Evaluate the feasibility and concrete attack vectors for the Kuramoto global synchronization "
            "threshold conjecture mu_c in [11/16 = 0.6875, 0.75] on simple connected graphs dtheta_i/dt = "
            "sum_{(i,j) in E} sin(theta_j - theta_i). Known world records: upper bound mu_c <= 0.75 (Kassabov-"
            "Strogatz-Townsend 2021) and lower bound mu >= 11/16 = 0.6875 via non-circulant 8-cluster graphs "
            "(Canale). Use research/search_literature, Python sandbox experiments with numpy/scipy/mpmath.iv "
            "(weighted k-cluster block graphs k in [9..24], searching equilibria grad E(theta*)=0 with "
            "Hessian lambda_2 > 0), and lean4_prove_certificate (prove a concrete graph/trigonometric/algebraic "
            "lemma in Lean 4 with zero sorry)."
        ),
    },
    {
        "cell": "cell-02",
        "slug": "shannon-capacity-c7",
        "discipline": "Information Theory / Extremal Combinatorics",
        "title": "Shannon Capacity of C_7: Theta(C_7) in [3.258789, 3.317667]",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "graph_theory",
            "conjecture_engine",
            "sequence_analyzer",
        ],
        "goal": (
            "Evaluate the feasibility and concrete attack vectors for the zero-error Shannon capacity Theta(C_7) "
            "= sup_k alpha(C_7^{\\boxtimes k})^{1/k}. Known 2026 bounds: Polak-Schrijver 367^{1/5}=3.2578, "
            "Itty et al. Jul 2026 (alpha(C_7^{10})>=134753, 3.25802), Yu Gao Jul 2026 (arXiv:2607.27869, "
            "3.25878915 <= Theta(C_7) <= Lovasz theta(C_7)=3.31766724). Use search_literature, Python sandbox "
            "experiments checking explicit independent sets in Z_7^k (k=2..6) and recursive gadget compositions, "
            "and lean4_prove_certificate (certify an explicit ZMod 7 / Finset independent-set witness or product "
            "bound in Lean 4 with zero sorry)."
        ),
    },
    {
        "cell": "cell-03",
        "slug": "grothendieck-kg3",
        "discipline": "Quantum Physics / SDP Optimization",
        "title": "Grothendieck Constant K_G(3) in [1.4367, 1.4546] & Bell Nonlocality",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "calculus_engine",
            "symbolic_calculus",
            "quantum_circuit",
            "service_quantumcomputingservice",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for tightening the real Grothendieck constant K_G(3) "
            "(2-qubit Werner state LHV threshold p_c = 1/K_G(3)). Known 2024-2026 bounds (Designolle et al., "
            "arXiv:2302.04721, arXiv:2409.03739): 1.4367 <= K_G(3) <= 1.4546. Use search_literature, Python "
            "sandbox experiments testing explicit Bell correlation matrices M and unit vectors in S^2 with exact "
            "classical max_{a,b in {-1,+1}} a^T M b to compute certified Q(M)/C(M) lower bounds (and spherical "
            "polytope inscribed radii for upper bounds), plus lean4_prove_certificate proving a concrete rational "
            "Bell/Grothendieck bound in Lean 4 with zero sorry."
        ),
    },
    {
        "cell": "cell-04",
        "slug": "frankl-union-closed",
        "discipline": "Theoretical CS / Combinatorics / Entropy",
        "title": "Frankl Union-Closed Conjecture (Entropic >0.383175 & Height h=5)",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "calculus_engine",
            "symbolic_calculus",
            "conjecture_engine",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for Frankl's 1979 union-closed sets conjecture. Known "
            "Nov 2026 records: universal entropic lower bound moved from Gilmer (3-sqrt(5))/2=0.381966 to Costa-"
            "Sadhu (0.382885) and Quantavane (Nov 2026: >= 0.383175); height <=4 closed by Tian (Aug 2026), h=5 "
            "and |U|>=13 open. Use search_literature, Python sandbox experiments with mpmath.iv / scipy testing "
            "multi-copy entropic kernel inequalities on [0,1]^k and small union-closed extremal families, plus "
            "lean4_prove_certificate certifying a concrete finite union-closed / lattice lemma in Lean 4."
        ),
    },
    {
        "cell": "cell-05",
        "slug": "fuglede-r1-coven-meyerowitz",
        "discipline": "Harmonic Analysis / Number Theory / Signals",
        "title": "Fuglede in R^1 & Coven-Meyerowitz Tiling Condition (T2)",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "sympy_prime_analysis",
            "number_theory_advanced",
            "conjecture_engine",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for the 1D Fuglede conjecture (last surviving dimension "
            "after R^2 fell in Jul 2026 via arXiv:2607.15632) and the Coven-Meyerowitz conjecture (every integer "
            "tiling A+B=Z_M satisfies (T1) and (T2)). Frontiers: Laba-Londner (2024-2026) and Kiss-Londner-"
            "Matolcsi-Somlai (functional T2 failures). Use search_literature, Python sandbox experiments with "
            "sympy.cyclotomic_poly testing non-fibered tilings A+B=Z_M on 3-prime/4-prime moduli M in "
            "{105, 180, 210, 315, 420, 630}, plus lean4_prove_certificate certifying a ZMod tiling/cyclotomic "
            "lemma in Lean 4 with zero sorry."
        ),
    },
    {
        "cell": "cell-06",
        "slug": "big-apn-n8",
        "discipline": "Symmetric Cryptography / Finite Fields",
        "title": "The Big APN Problem (n=8 Non-Quadratic Permutations on GF(2^8))",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "number_theory_advanced",
            "conjecture_engine",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for The Big APN Problem in dimension n=8: existence of "
            "a bijective S-box F: F_{2^8} -> F_{2^8} with differential uniformity delta(F)=2 (AES inverse has "
            "delta=4). Millions of quadratic APN functions (Beierle et al. 2025-2026) are not CCZ-equivalent to "
            "permutations; non-quadratic (degree 3..7) symmetric families remain open. Use search_literature, "
            "Python sandbox experiments computing exact DDT tables and defect sum max(0, DDT[a,b]-2)^2 over "
            "non-quadratic sparse/Feistel/subgroup-invariant bijections on GF(2^8), plus lean4_prove_certificate "
            "certifying a finite XOR/differential/bijection lemma in Lean 4."
        ),
    },
    {
        "cell": "cell-07",
        "slug": "crnt-groebner-acr",
        "discipline": "Systems Biology / Mathematical Chemistry",
        "title": "CRNT: Quasi-Triangular Groebner Bases & ACR + Multistationarity",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "symbolic_calculus",
            "sympy_solve_equation",
            "computational_chemistry",
            "population_selection_certificate",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for open algebraic frontiers in Chemical Reaction Network "
            "Theory (CRNT): (1) the 2025 conjecture on quasi-triangular Groebner bases for pairwise bimolecular "
            "steady-state ideals, and (2) exact coexistence boundaries between Absolute Concentration Robustness "
            "(ACR) and multistationarity/Hopf bifurcations. Use search_literature, Python sandbox experiments "
            "using sympy.groebner and Sturm/Routh-Hurwitz positive-root checks on concrete 3..5-species networks, "
            "plus lean4_prove_certificate proving a concrete polynomial steady-state / ACR identity in Lean 4."
        ),
    },
    {
        "cell": "cell-08",
        "slug": "extremal-code-72-36-16",
        "discipline": "Coding Theory / Lattices",
        "title": "Extremal Doubly-Even Self-Dual Binary Code [72, 36, 16]",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "conjecture_engine",
            "number_theory_advanced",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for Sloane's 1973 open problem: existence of an extremal "
            "Type II doubly-even self-dual binary code [72, 36, 16]. Known milestones: [24,12,8] Golay and "
            "[48,24,12] QR; only small automorphism groups (trivial, Z_5, etc.) remain open for n=72. Use "
            "search_literature, Python sandbox experiments implementing exact GF(2) self-orthogonality (G G^T = 0 "
            "mod 2, weights mod 4) and minimum-weight distance checks on [24,12,8] calibration + Z_5/bordered "
            "double-circulant n=72 candidates, plus lean4_prove_certificate certifying a GF(2) code lemma."
        ),
    },
    {
        "cell": "cell-09",
        "slug": "kissing-number-5d",
        "discipline": "Discrete Geometry / Spherical Codes",
        "title": "5D Kissing Number tau_5 in {40, 41, 42, 43}",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "calculus_engine",
            "symbolic_calculus",
        ],
        "goal": (
            "Evaluate the feasibility and attack vectors for pinning down the 5-dimensional kissing number "
            "tau_5 in {40, 41, 42, 43} (2026 Lasserre upper bound reduced tau_5 from 44 to 43; D_5 lattice gives "
            "40). Use search_literature, Python sandbox experiments verifying the exact rational D_5 40-point "
            "kissing set on S^4, running projected gradient / minimax inner-product optimization for N=41 points "
            "(measuring min max_{i<j} <x_i,x_j> vs 1/2), and Delsarte Gegenbauer LP checks in R^5, plus "
            "lean4_prove_certificate certifying an exact rational D_5 inner-product/kissing theorem in Lean 4."
        ),
    },
    {
        "cell": "cell-10",
        "slug": "audit-openai-math-main",
        "discipline": "Formal Audit / Anti-Black-Box",
        "title": "Formal Audit & Counterexample Search on Unformalized openai/math-main",
        "tools": [
            "lean4_prove_certificate",
            "math_repository_discovery",
            "graph_theory",
            "number_theory_advanced",
            "sympy_solve_equation",
            "conjecture_engine",
        ],
        "goal": (
            "Evaluate the feasibility of finding concrete counterexamples or gaps in unformalized manuscripts "
            "inside a local OpenAI math snapshot (configured via $AMY_OPENAI_MATH_DIR or 'reports/openai_math/math-main/'). "
            "Inspect CONTENTS.md in Python, filter strictly for result families that have NO ([Lean](lean/docs/...)) "
            "link (e.g. combinatorics, graph theory, discrete geometry, finite algebra), inspect concrete finite "
            "constructions in their local LaTeX source ('preprints/<slug>/build/*.tex'), stress-test explicit "
            "formulas or small-n claims with sympy/numpy/networkx in the Python sandbox, and use "
            "lean4_prove_certificate to formalize either a finite counterexample or a verified sub-lemma."
        ),
    },
]

OPERATING_CONTRACT_TEMPLATE = """PORTFOLIO RECONNAISSANCE OPERATING CONTRACT ({cell} — {title}):
1. Stay strictly within this single problem domain ({discipline}). Do NOT pivot to unrelated physics/chemistry/other problems.
2. Execute a real glass-box workflow across your bounded 12-cycle budget:
   - Grounding: run 1-2 search_literature or research queries (or math_repository_discovery) to check live 2026 literature/tools.
   - Computation: run concrete Python sandbox experiments (`experiment` action; numpy, scipy, sympy, mpmath, networkx are available; no internet inside sandbox) computing real exact metrics, bounds, witnesses, or small-n checks benchmarked against the 2026 world record.
   - Formal Verification: invoke `run_scientific_tool` with `tool_name="lean4_prove_certificate"`, `domain="mathematics"`, and `tool_input` as a strict JSON string {{"theorem_name": "...", "lean_code": "..."}} containing a non-trivial Lean 4 proof (with zero `sorry` and zero `axiom`) relevant to your problem. Note: avoid broad `import Mathlib` (use targeted imports like `import Mathlib.Data.Nat.Prime.Basic` or pure Lean 4 Core + `decide`/`omega`) so Lean compiles quickly.
3. Never invent numbers, citations, or experiment IDs. Distinguish verified measurements/theorems from conjectures.
4. Before cycle 12 ends (at cycle 11 or 12), call `finish_session` with nonempty `content` and exact `session_summary`: {{"reason": "...", "experiment_ids": [...], "unresolved": [...], "next_steps": [...]}} PLUS a top-level `assessment` object with: best_metric_achieved, world_record_target, verified_experiment_ids, lean4_verified_experiment_ids, bottlenecks, breakthrough_feasibility_1_to_10 (integer 1..10), and recommended_attack_vector."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_cell_config(base_cfg: dict, spec: dict, *, max_cycles: int) -> dict:
    import copy
    cfg = copy.deepcopy(base_cfg)
    cfg["mission"] = {
        "goal": spec["goal"],
        "description": f"[{spec['cell']}] {spec['title']}",
        "urgency": "high",
    }
    cfg["llm"].update(
        {
            "provider": "ollama_cloud",
            "base_url": "https://ollama.com/api",
            "max_concurrency": 1,
            "total_timeout": 240,
            "read_timeout": 240,
            "tool_observation_mode": "certified_summary",
            "experiment_receipt_context": True,
        }
    )
    cfg["llm"]["reasoner"] = {
        "model": "muse-spark-open",
        "temperature": 0.4,
        "max_tokens": 16384,
        "num_ctx": 65536,
        "think": True,
    }
    cfg["llm"]["fast"] = {
        "model": "glm-5.4",
        "temperature": 0.2,
        "max_tokens": 4096,
        "num_ctx": 32768,
        "think": False,
    }
    cfg["llm"]["reflection"] = {
        "max_tokens": 8192,
        "think": False,
    }
    cfg["atlas"] = {
        "model": "muse-spark-open",
        "peer_review_timeout_seconds": 90,
    }
    contract = OPERATING_CONTRACT_TEMPLATE.format(
        cell=spec["cell"], title=spec["title"], discipline=spec["discipline"]
    )
    cfg["heartbeat"] = {
        "max_cycles": max_cycles,
        "base_interval_seconds": 1,
        "focused_interval_seconds": 1,
        "idle_interval_seconds": 2,
        "max_cycles_before_reflection": 4,
        "memory_checkpoint_interval": 4,
        "continuous_mission": False,
        "require_tool_certificate": False,
        "require_session_synthesis_validation": False,
        "max_consecutive_decision_failures": 5,
        "max_total_decision_failures": 12,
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
        "operating_contract": contract,
    }
    cfg["evidence"] = {
        "enabled": True,
        "root": "./data/execution_evidence",
        "provenance_per_run": False,
    }
    cfg["memory"].update(
        {
            "namespace_by_mission": True,
            "mission_namespace": spec["slug"],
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
        "max_execution_time": 120,
        "max_memory_mb": 2048,
        "allowed_languages": ["python"],
    }
    cfg["logging"] = {
        "level": "INFO",
        "thought_log_path": "./logs/stream_of_consciousness.jsonl",
        "action_log_path": "./logs/actions.jsonl",
    }
    return cfg


def prepare_campaign(campaign_dir: Path, *, max_cycles: int, cells_filter: list[str] | None) -> dict:
    campaign_dir = campaign_dir.resolve()
    campaign_dir.mkdir(parents=True, exist_ok=False)
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    selected = [s for s in PORTFOLIO_MISSIONS if not cells_filter or s["cell"] in cells_filter]
    if not selected:
        raise ValueError("No portfolio cells selected")

    manifest_cells = []
    for spec in selected:
        cell_dir = campaign_dir / spec["cell"]
        cell_dir.mkdir(parents=True, exist_ok=False)
        for sub in ("data", "logs", "reports", "papers", "sandbox/scripts"):
            (cell_dir / sub).mkdir(parents=True, exist_ok=True)
        cfg = build_cell_config(base_cfg, spec, max_cycles=max_cycles)
        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        cfg_path = cell_dir / "config.yaml"
        cfg_path.write_bytes(cfg_bytes)
        manifest_cells.append(
            {
                "cell": spec["cell"],
                "slug": spec["slug"],
                "title": spec["title"],
                "discipline": spec["discipline"],
                "cell_dir": str(cell_dir),
                "config_path": str(cfg_path),
                "config_sha256": _sha256_bytes(cfg_bytes),
                "max_cycles": max_cycles,
                "tools": spec["tools"],
            }
        )

    plan = {
        "schema": "amy.portfolio_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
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
        raise FileExistsError("Campaign already started in this directory; prepare a fresh path")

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
        "schema": "amy.portfolio_pass.run.v1",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "wall_timeout_seconds": wall_timeout_s,
        "status": "running",
        "cells": {},
    }
    children: list[tuple[str, subprocess.Popen | asyncio.subprocess.Process]] = []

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
        for cell, proc in children:
            if proc.returncode is None:
                proc.send_signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(
                asyncio.gather(*(wait_one(cell, proc) for cell, proc in children if proc.returncode is None)),
                timeout=grace_s,
            )
        except asyncio.TimeoutError:
            for cell, proc in children:
                if proc.returncode is None:
                    proc.kill()
            await asyncio.gather(*(proc.wait() for _, proc in children))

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
    p_prep.add_argument("--campaign-dir", required=True, type=Path)
    p_prep.add_argument("--max-cycles", type=int, default=12)
    p_prep.add_argument("--cells", default=None, help="Comma-separated subset e.g. cell-01,cell-02")

    p_run = sub.add_parser("run")
    p_run.add_argument("--campaign-dir", required=True, type=Path)
    p_run.add_argument("--wall-timeout", type=int, default=1500)
    p_run.add_argument("--grace-seconds", type=int, default=120)

    args = parser.parse_args()
    if args.cmd == "prepare":
        cells = [c.strip() for c in args.cells.split(",") if c.strip()] if args.cells else None
        plan = prepare_campaign(args.campaign_dir, max_cycles=args.max_cycles, cells_filter=cells)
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
