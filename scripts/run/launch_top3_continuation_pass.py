#!/usr/bin/env python3
"""Fork pass-01 states and launch 10 isolated full-A.M.Y continuation cells across Top-3 problems & rotated models."""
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
DEFAULT_PASS01_DIR = ROOT / "output" / "amy-portfolio-pass-20261209" / "pass-01"

CONTINUATION_CELLS: list[dict] = [
    # --- Frankl Union-Closed (4 agents: 4 distinct frontier models) ---
    {
        "cell": "frankl-01",
        "parent_cell": "cell-04",
        "problem": "Frankl Union-Closed Conjecture",
        "model": "muse-spark-open",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "calculus_engine", "symbolic_calculus", "conjecture_engine"],
    },
    {
        "cell": "frankl-02",
        "parent_cell": "cell-04",
        "problem": "Frankl Union-Closed Conjecture",
        "model": "glm-5.4",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "calculus_engine", "symbolic_calculus", "conjecture_engine"],
    },
    {
        "cell": "frankl-03",
        "parent_cell": "cell-04",
        "problem": "Frankl Union-Closed Conjecture",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "calculus_engine", "symbolic_calculus", "conjecture_engine"],
    },
    {
        "cell": "frankl-04",
        "parent_cell": "cell-04",
        "problem": "Frankl Union-Closed Conjecture",
        "model": "ergo",
        "think_reasoner": False,
        "max_tokens_reasoner": 16384,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "calculus_engine", "symbolic_calculus", "conjecture_engine"],
    },
    # --- CRNT Groebner & ACR/Multistationarity (3 agents: 3 models) ---
    {
        "cell": "crnt-01",
        "parent_cell": "cell-07",
        "problem": "CRNT Groebner Bases & ACR/Multistationarity",
        "model": "muse-spark-open",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "symbolic_calculus", "sympy_solve_equation", "computational_chemistry", "population_selection_certificate"],
    },
    {
        "cell": "crnt-02",
        "parent_cell": "cell-07",
        "problem": "CRNT Groebner Bases & ACR/Multistationarity",
        "model": "glm-5.4",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "symbolic_calculus", "sympy_solve_equation", "computational_chemistry", "population_selection_certificate"],
    },
    {
        "cell": "crnt-03",
        "parent_cell": "cell-07",
        "problem": "CRNT Groebner Bases & ACR/Multistationarity",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "symbolic_calculus", "sympy_solve_equation", "computational_chemistry", "population_selection_certificate"],
    },
    # --- Shannon Capacity of C_7 (3 agents: 3 models) ---
    {
        "cell": "shannon-01",
        "parent_cell": "cell-02",
        "problem": "Shannon Capacity of C_7",
        "model": "muse-spark-open",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "graph_theory", "conjecture_engine", "sequence_analyzer"],
    },
    {
        "cell": "shannon-02",
        "parent_cell": "cell-02",
        "problem": "Shannon Capacity of C_7",
        "model": "glm-5.4",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "graph_theory", "conjecture_engine", "sequence_analyzer"],
    },
    {
        "cell": "shannon-03",
        "parent_cell": "cell-02",
        "problem": "Shannon Capacity of C_7",
        "model": "kimi-k3.1-pro",
        "think_reasoner": True,
        "max_tokens_reasoner": 32768,
        "tools": ["lean4_prove_certificate", "math_repository_discovery", "graph_theory", "conjecture_engine", "sequence_analyzer"],
    },
]

PROBLEM_CONTINUATION_GOALS = {
    "cell-04": (
        "CONTINUATION FROM pass-01 cell-04 (Frankl Union-Closed Conjecture): Your prior run verified Gilmer's "
        "c*=(3-sqrt(5))/2=0.38196601125 tight bound, showed 2-copy failure at 0.382885 and 0.383175, and got "
        "discrete k=3,4 candidates (0.396, 0.437) but hit a string bug in mpmath.iv and Lean4 biUnion_insert. "
        "DO NOT repeat basic Gilmer checks. Advance directly to: (1) rigorous mpmath.iv (using direct mpf "
        "endpoints iv.mpf([mpf(lo), mpf(hi)]) and .a/.b without str()) branch-and-bound on coupled k=2,3 "
        "entropic kernels (distinguishing independent product vs true union-closed joint constraints vs "
        "Quantavane Nov 2026 >=0.383175); (2) exact z3 / ortools CP-SAT checks on height h=5 critical "
        "lattices and |U|>=13 extremal candidates; (3) non-vacuous Lean 4 formal proof of finite union-closed "
        "closure/biUnion or explicit witness (zero sorry, zero type redefinitions)."
    ),
    "cell-07": (
        "CONTINUATION FROM pass-01 cell-07 (CRNT Groebner Bases & ACR/Multistationarity): Your prior run proved "
        "under one lex ordering that N2 dimer and N3 triangle are quasi-triangular while N1_3sp_chain and "
        "N3_4sp_chain are NOT, and hit subprocess blocks on Sturm/Hurwitz plus missing Omega.olean in Lean 4. "
        "DO NOT repeat pass-01's 3-network baseline. Advance directly to: (1) exhaustive sympy.groebner census "
        "across ALL variable permutations and monomial orders (lex, grlex, grevlex) on 3-5 species pairwise "
        "bimolecular networks to distinguish true all-order counterexamples from variable-order artifacts; "
        "(2) pure in-memory sympy.sturm(), Hurwitz determinants, and z3 real-root checks (no subprocess) "
        "characterizing exact ACR + multistationarity/Hopf coexistence boundaries; (3) non-vacuous Lean 4 proof "
        "(Int/Rat Core/omega, avoiding missing Mathlib.Tactic.Omega/Ring) of an explicit steady-state / ACR "
        "factorization or bifurcation polynomial witness."
    ),
    "cell-02": (
        "CONTINUATION FROM pass-01 cell-02 (Shannon Capacity of C_7): Your prior run certified alpha(C_7^2)=10 "
        "in Python and Lean 4 (c7_sq_alpha_ge_10) and plateaued at 296 in C_7^5 using slow naive Python SA. "
        "Exact solvers ortools (CP-SAT) and python-sat (pysat Solver / RC2) are NOW INSTALLED. DO NOT repeat "
        "C_7^2=10 or naive loops. Advance directly to: (1) ortools CP-SAT & pysat with cyclic/dihedral symmetry "
        "breaking on Z_7^3 (target exact alpha=33), Z_7^4 (target >=108), and Z_7^5 (push past 296 toward "
        "Polak-Schrijver 367 and test 368+); (2) implement and test Yu Gao's arXiv:2607.27869 recursive gadget "
        "composition in Python (beating 3.25878915 if possible); (3) non-vacuous Lean 4 native_decide proof "
        "certifying an explicit independent set of size >=33 in C_7^3 (or larger in C_7^4) with zero sorry."
    ),
}

CONTINUATION_CONTRACT = """CONTINUATION CAMPAIGN OPERATING CONTRACT ({cell} | Model: {model} | Parent: {parent_cell}):
1. You have full inherited episodic memory, semantic claims/facts, execution_receipts, and persisted subgoals from pass-01. Continue from where pass-01 stopped — do NOT redo basic calibration steps already in your receipts.
2. Stay strictly inside {problem}. Do NOT drift to unrelated problems.
3. Exact solvers installed and ready in Python sandbox: numpy, scipy, sympy, mpmath (mpmath.iv), networkx, pandas, python-sat (pysat), ortools (cp_model), z3. Print compact summaries (<4,000 chars); do NOT try to open blobs/*.bin.
4. Use run_scientific_tool (`tool_name="lean4_prove_certificate"`, `domain="mathematics"`) to verify at least one substantive non-vacuous Lean 4 proof (zero sorry, zero axioms, zero core-type redefinitions like `abbrev Real := Int`). Avoid broad `import Mathlib`.
5. Before cycle 14 ends (cycle 13 or 14), call `finish_session` with nonempty `content`, `session_summary` (`reason`, `experiment_ids`, `unresolved`, `next_steps`), AND top-level `assessment` (`best_metric_achieved`, `delta_over_pass01`, `world_record_target`, `verified_experiment_ids`, `lean4_verified_experiment_ids`, `bottlenecks`, `breakthrough_feasibility_1_to_10`, `recommended_attack_vector`)."""


def _copy_parent_state(parent_dir: Path, cell_dir: Path, slug: str, finish_summary: dict | None) -> dict:
    # Copy mission memory, provenance experiments, sealed execution_evidence origin run, and skill library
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

    # Seed goal_stack.json from parent's unresolved + next_steps so Cycle 1 attacks the real frontier
    subgoals = []
    if isinstance(finish_summary, dict):
        items = list(finish_summary.get("next_steps") or []) + list(finish_summary.get("unresolved") or [])
        seen = set()
        now = time.time()
        for idx, text in enumerate(items[:6]):
            clean = str(text).strip()
            if not clean or clean.lower() in seen:
                continue
            seen.add(clean.lower())
            subgoals.append(
                {
                    "id": uuid.uuid4().hex[:8],
                    "description": clean,
                    "parent_id": None,
                    "status": "active",
                    "priority": round(max(0.5, 0.95 - 0.05 * idx), 2),
                    "created_at": now,
                    "completed_at": None,
                    "retired_at": None,
                    "retirement_reason": "",
                    "depth": 1,
                    "result": "",
                    "attempts": 0,
                    "max_attempts": 5,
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


def prepare_continuation(pass01_dir: Path, pass02_dir: Path, *, max_cycles: int, cells_filter: list[str] | None) -> dict:
    pass01_dir = pass01_dir.resolve()
    pass02_dir = pass02_dir.resolve()
    pass02_dir.mkdir(parents=True, exist_ok=False)

    audit_path = pass01_dir / "sha256_manifest_and_audit.json"
    parent_audit = json.loads(audit_path.read_text(encoding="utf-8"))
    by_parent = {c["cell"]: c for c in parent_audit["cells"]}
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))

    selected = [s for s in CONTINUATION_CELLS if not cells_filter or s["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")

    manifest_cells = []
    for spec in selected:
        parent_id = spec["parent_cell"]
        parent_info = by_parent[parent_id]
        parent_dir = pass01_dir / parent_id
        slug = parent_info["slug"]
        finish_summary = ((parent_info.get("session_finish") or {}).get("action_result") or {}).get("summary")

        cell_dir = pass02_dir / spec["cell"]
        cell_dir.mkdir(parents=True, exist_ok=False)
        inherited = _copy_parent_state(parent_dir, cell_dir, slug, finish_summary)

        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {
            "goal": PROBLEM_CONTINUATION_GOALS[parent_id],
            "description": f"[{spec['cell']} | {spec['model']}] {spec['problem']} (cont. {parent_id})",
            "urgency": "high",
        }
        cfg["llm"].update(
            {
                "provider": "ollama_cloud",
                "base_url": "https://ollama.com/api",
                "max_concurrency": 1,
                "total_timeout": 300,
                "read_timeout": 300,
                "tool_observation_mode": "certified_summary",
                "experiment_receipt_context": True,
            }
        )
        cfg["llm"]["reasoner"] = {
            "model": spec["model"],
            "temperature": 0.4 if spec["think_reasoner"] else 0.3,
            "max_tokens": spec["max_tokens_reasoner"],
            "num_ctx": 65536,
            "think": spec["think_reasoner"],
        }
        cfg["llm"]["fast"] = {
            "model": spec["model"],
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
            "model": spec["model"],
            "peer_review_timeout_seconds": 90,
        }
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
            "operating_contract": CONTINUATION_CONTRACT.format(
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
            "max_execution_time": 120,
            "max_memory_mb": 2048,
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
                "title": f"{spec['problem']} ({spec['model']})",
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
        "schema": "amy.top3_continuation_pass.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "parent_campaign_dir": str(pass01_dir),
        "max_cycles": max_cycles,
        "cells": manifest_cells,
    }
    (pass02_dir / "campaign_plan.json").write_text(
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
        "schema": "amy.top3_continuation_pass.run.v1",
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
    p_prep.add_argument("--pass01-dir", type=Path, default=DEFAULT_PASS01_DIR)
    p_prep.add_argument("--campaign-dir", required=True, type=Path)
    p_prep.add_argument("--max-cycles", type=int, default=14)
    p_prep.add_argument("--cells", default=None)

    p_run = sub.add_parser("run")
    p_run.add_argument("--campaign-dir", required=True, type=Path)
    p_run.add_argument("--wall-timeout", type=int, default=1800)
    p_run.add_argument("--grace-seconds", type=int, default=120)

    args = parser.parse_args()
    if args.cmd == "prepare":
        cells = [c.strip() for c in args.cells.split(",") if c.strip()] if args.cells else None
        plan = prepare_continuation(
            args.pass01_dir, args.campaign_dir, max_cycles=args.max_cycles, cells_filter=cells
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
