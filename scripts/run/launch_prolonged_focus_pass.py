#!/usr/bin/env python3
"""Fork verified pass-02 state and launch 6 prolonged isolated kimi-k3.1-pro A.M.Y cells on a single problem."""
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
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
DEFAULT_PARENT_DIR = ROOT / "output" / "amy-portfolio-pass-20261209" / "pass-02"

SHANNON_TOOLS = [
    "lean4_prove_certificate",
    "math_repository_discovery",
    "graph_theory",
    "conjecture_engine",
    "sequence_analyzer",
]

PROLONGED_CELLS: list[dict] = [
    {
        "cell": "shannon-deep-01",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 1 — Exact alpha(C_7^4) >= 108): "
            "You already verified alpha(C_7^3) >= 33 (3.55s CP-SAT + Lean 4 c7_cube_alpha_ge_33) and hit "
            "incumbent 100 / bound 147 in C_7^4 (target >= 108). DO NOT repeat C_7^2 or plain C_7^3=33 search. "
            "Break D_7 wr S_4 symmetry completely: fix (0,0,0,0), enforce lexicographic orbit symmetry-breaking "
            "constraints on first non-zero coordinates, use 2x2x2x2 box-clique constraints plus odd-hole/clique cuts "
            "in OR-Tools CP-SAT and pysat (RC2/Cadical195) with solver.parameters.num_search_workers=1 and "
            "180-300s budgets to push alpha(C_7^4) strictly past 100 toward >=108 and tighten the upper bound "
            "below 147. Certify every improved witness pairwise in Python and formalize it in Lean 4 (native_decide)."
        ),
        "subgoals": [
            "Formulate full D_7 wr S_4 symmetry-breaking + 2x2x2x2 box-cliques + odd-hole cuts in OR-Tools CP-SAT (num_search_workers=1) for C_7^4.",
            "Run targeted 180-300s CP-SAT and pysat (Cadical195/RC2) searches pushing C_7^4 incumbent strictly past 100 toward >=108.",
            "Tighten the exact CP-SAT / MaxSAT upper bound on alpha(C_7^4) strictly below 147 via valid clique/odd-hole cuts.",
            "Verify every improved C_7^4 witness pairwise in Python and seal a non-vacuous Lean 4 native_decide certificate.",
        ],
    },
    {
        "cell": "shannon-deep-02",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 2 — Exact alpha(C_7^3)=33 Tightness & 33-Set Structural Lifting): "
            "Certify UNSAT for size 34 in C_7^3 (exact alpha(C_7^3)=33) using pysat (Cadical195/RC2) and OR-Tools CP-SAT "
            "with full D_7 wr S_3 symmetry breaking (num_search_workers=1), enumerate inequivalent maximal 33-sets up to "
            "automorphism, test which 33-set orbit classes yield the strongest non-product liftings / coset packings in "
            "C_7^5 and C_7^6, and formalize an exact structural or upper-bound certificate in Lean 4."
        ),
        "subgoals": [
            "Certify UNSAT for size 34 in C_7^3 via pysat (Cadical195/RC2) and CP-SAT (num_search_workers=1) with full D_7 wr S_3 symmetry breaking.",
            "Enumerate all inequivalent 33-vertex independent sets in C_7^3 up to D_7 wr S_3 automorphisms.",
            "Test coset packings / cross-layer non-product liftings from each 33-set class into C_7^5 (target >330) and C_7^6.",
            "Formalize a non-vacuous Lean 4 structural or exact bound certificate for C_7^3.",
        ],
    },
    {
        "cell": "shannon-deep-03",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 3 — C_7^5 Orbit-Quotient Breakthrough toward 367/368+): "
            "You already verified 330 vertices in C_7^5 (10x33 tensor product). Systematically enumerate cyclic, "
            "diagonal-translation (<(1,a,b,c,d)> of order 7), 2D linear subspace (order 49), and dihedral/reflection "
            "subgroups H <= Z_7^5 semidirect (D_7 wr S_5) to construct compact weighted independent-set quotient graphs "
            "(<= 2,401 weighted orbits). Solve exact MWIS via OR-Tools CP-SAT (num_search_workers=1, up to 300s) "
            "strictly beating 330 toward Polak-Schrijver 367 and testing 368+. Verify every witness pairwise in "
            "original C_7^5 (16,807 vertices) and formalize in Lean 4 if compact."
        ),
        "subgoals": [
            "Sweep cyclic/diagonal order-7 and order-49 linear subgroups in Z_7^5 semidirect (D_7 wr S_5) producing valid weighted quotient graphs.",
            "Include dihedral/reflection and permutation+shift subgroups targeting quotient sizes 343 to 2,401 orbits.",
            "Run exact OR-Tools CP-SAT MWIS (num_search_workers=1, up to 300s) on top quotient graphs to beat 330 toward 367/368+.",
            "Independently verify lifted C_7^5 witnesses pairwise (n=16,807) and certify compact group-orbit or witness certificates in Lean 4.",
        ],
    },
    {
        "cell": "shannon-deep-04",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 4 — LNS + CP-SAT Ruin-and-Recreate Hybrid on C_7^5 & C_7^4): "
            "Seed directly from the verified 330-vertex C_7^5 (10x33) and 100-vertex C_7^4 witnesses. Implement iterative "
            "Large Neighborhood Search (LNS / Ruin-and-Recreate) that unfixes 200-800 vertices along hyperplane slices, "
            "random conflict balls, or twisted fibers and solves exact sub-MWIS using OR-Tools CP-SAT "
            "(num_search_workers=1, 5-30s per subproblem inside a 300s loop), combined with 2-for-1 / 3-for-2 augmenting "
            "swaps (Tabu/ILS) to break tensor-product structure strictly past 330 toward 367+ (and past 100 in C_7^4). "
            "Verify every improved witness pairwise and certify in Lean 4."
        ),
        "subgoals": [
            "Reconstruct verified 330-vertex C_7^5 and 100-vertex C_7^4 seeds in-memory and validate pairwise independence.",
            "Implement LNS Ruin-and-Recreate (200-800 unfixed vertices per step) with exact OR-Tools CP-SAT sub-MWIS (num_search_workers=1).",
            "Combine multi-neighborhood perturbations (hyperplane slices, twisted fibers, 2-for-1/3-for-2 augmenting swaps) to surpass 330 in C_7^5 and 100 in C_7^4.",
            "Verify any record improvement pairwise and formalize witness or improvement lemma in Lean 4.",
        ],
    },
    {
        "cell": "shannon-deep-05",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 5 — Algebraic/Modular Lattices & Recursive Composition on C_7^5, C_7^6, C_7^10): "
            "Explore generalized modular linear/affine codes (sum c_i x_i mod m in R), Polak-Schrijver / Baumert-style "
            "coset packings, shifted hyperplanes, and product-plus-patching / recursive gadget lifting across C_7^5, "
            "C_7^6 (target 1198), and C_7^10 = C_7^5 x C_7^5 (push past 108,900 toward 135,072 / rate 3.25878915). "
            "Test explicit algebraic constructions, verify pairwise/tensor soundness, and formalize any clean algebraic "
            "independence criterion or witness in Lean 4."
        ),
        "subgoals": [
            "Sweep generalized modular affine/lattice codes and coset packings in C_7^5 and C_7^6 for sets exceeding product bounds.",
            "Test product-plus-patching and twisted blow-up gadgets on C_7^5, C_7^6 (toward 1198), and C_7^10 (past 108,900).",
            "Cross-check candidate constructions algebraically and verify small/medium instances exhaustively pairwise.",
            "Formalize a clean algebraic independence criterion or explicit witness theorem in Lean 4.",
        ],
    },
    {
        "cell": "shannon-deep-06",
        "parent_cell": "shannon-03",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": SHANNON_TOOLS,
        "goal": (
            "PROLONGED CONTINUATION FROM pass-02 shannon-03 (Vector 6 — Exact Upper Bounds & Lean 4 Dual Certificates): "
            "Compute exact/high-precision LP and SDP upper-bound certificates (scipy.optimize.linprog, sympy, mpmath, "
            "OR-Tools LP/CP duals) for alpha(C_7^3), alpha(C_7^4), and alpha(C_7^5) using 2^k box-cliques, odd-hole/anti-hole "
            "cuts, Lovasz theta, and Schrijver theta'. Formalize a NON-VACUOUS Lean 4 rational/integer dual upper-bound "
            "certificate (e.g., exact integer-scaled clique-cover dual weights proving alpha(C_7^k) <= U cleanly with "
            "omega/native_decide, zero sorry, zero axioms)."
        ),
        "subgoals": [
            "Compute exact LP fractional clique-cover / box-clique + odd-hole duals for alpha(C_7^3) and alpha(C_7^4) using scipy/OR-Tools/sympy.",
            "Compute exact rational Schrijver theta' / strengthened LP-SDP upper bounds for C_7^3, C_7^4, and C_7^5.",
            "Extract integer-scaled verifiable dual upper-bound certificates tight enough to improve or certify known bounds.",
            "Formalize a non-vacuous Lean 4 dual upper-bound theorem alpha(C_7^k) <= U (zero sorry, zero axioms).",
        ],
    },
]

PROLONGED_CONTRACT = """PROLONGED CONTINUATION CAMPAIGN OPERATING CONTRACT ({cell} | Model: {model} | Parent: {parent_cell}):
1. You have full inherited memory (pass-01 -> pass-02 -> pass-03), 18+ execution_receipts, and specialized cycle-1 subgoals for YOUR unique attack vector. Do NOT waste cycles repeating C_7^2=10 or basic calibration already verified in your receipts.
2. Stay strictly inside {problem} and pursue YOUR assigned attack vector in depth across this prolonged 40-cycle budget.
3. Exact solvers installed and ready in Python sandbox (max_execution_time=360s, max_memory_mb=3072): numpy, scipy, sympy, mpmath, networkx, pandas, python-sat (pysat), ortools (cp_model), z3.
4. CRITICAL macOS RLIMIT_CPU RULE FOR OR-TOOLS CP-SAT: The sandbox enforces POSIX RLIMIT_CPU=365s SUMMED ACROSS ALL CPU THREADS. ALWAYS set `solver.parameters.num_search_workers = 1` (or keep `num_search_workers * max_time_in_seconds <= 320`, never multi-worker defaults!) so CP-SAT is NEVER killed by SIGXCPU and always returns its best incumbent/bound cleanly.
5. Do NOT use `subprocess`, `exec(`, `eval(`, `importlib`, or read `blobs/*.bin`. Print compact summaries (<4,000 chars); save/verify large witness lists in-memory and print exact witness SHA-256 + sample coordinates (plus full compact list if <=3,500 chars).
6. Use run_scientific_tool (`tool_name="lean4_prove_certificate"`, `domain="mathematics"`, up to 32,768 chars supported) for substantive non-vacuous Lean 4 proofs (flat Nat base-7 vertices in `List Nat` + `native_decide`/`omega`, zero `sorry`, zero custom `axiom`, zero core-type redefinitions). Avoid broad `import Mathlib`.
7. Budget management (40 cycles, wall timeout 7,200s): Work methodically, pivot early if an approach stalls, validate every claim rigorously, and call `finish_session` around cycle 38-40 (or earlier if you achieve a verified breakthrough) with nonempty `content`, `session_summary` (`reason`, `experiment_ids`, `unresolved`, `next_steps`), AND top-level `assessment` (`best_metric_achieved`, `delta_over_pass02`, `world_record_target`, `verified_experiment_ids`, `lean4_verified_experiment_ids`, `bottlenecks`, `breakthrough_feasibility_1_to_10`, `recommended_attack_vector`)."""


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

    # Seed specialized per-cell subgoals so the 6 Kimi agents diverge immediately from Cycle 1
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

    selected = [s for s in PROLONGED_CELLS if not cells_filter or s["cell"] in cells_filter]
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
            "description": f"[{spec['cell']} | {spec['model']}] {spec['problem']} (prolonged cont. {parent_id})",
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
            "operating_contract": PROLONGED_CONTRACT.format(
                cell=spec["cell"],
                model=spec["model"],
                parent_cell=parent_id,
                problem=spec["problem"],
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
            "max_memory_mb": 3072,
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
                "title": f"{spec['problem']} ({spec['cell']} | {spec['model']})",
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
        "schema": "amy.prolonged_focus_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "parent_campaign_dir": str(parent_dir),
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
        "schema": "amy.prolonged_focus_pass.run.v1",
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
    p_prep.add_argument("--max-cycles", type=int, default=40)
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
