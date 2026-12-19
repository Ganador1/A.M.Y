#!/usr/bin/env python3
"""run-05: 10 full-A.M.Y agents on six NEW combinatorial frontiers (2026-12-18 batch).

Families (records checked on 2026-12-18 by 5 research agents and an adversarial re-check; see
core/sota_seeds/combinatorial_frontier_v2.py V2_SOTA_BASELINES): optimal sorting networks (size and depth),
(k,g)-cages, qubit stabilizer codes (Grassl tables), LABS energies, exact matrix-multiplication ranks and
covering arrays. Same runtime as run-04 (launch_near_record_v2_pass.py): host verifiers, workspace harvest,
background solver jobs, forked SAT with hard limits, source manifest and seal roots. No previous-run seeds:
these problems are new to A.M.Y, so boards start empty and every verified witness is classified against the
published record.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.frontier_board import FrontierBoard  # noqa: E402
from core.sota_seeds.open_math_frontier import OPEN_MATH_VERIFIERS  # noqa: E402
from core.sota_seeds.combinatorial_frontier_v2 import V2_SOTA_BASELINES  # noqa: E402

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
MODEL_NAME = "deepseek-v4.1-flash:1214"
SCHEMA = "amy.combinatorial_v3_pass.v1"
CAMPAIGN_BASE = ROOT / "output" / "amy-combinatorial-20261218"

ACTIONS = ["research", "search_literature", "experiment", "run_scientific_tool", "decompose_goal",
           "create_skill", "write_paper", "think_more", "finish_session"]
TOOLS = ["sat_solve", "cpsat_solve", "milp_solve", "graph_analyze", "smt_solve", "frontier_verify",
         "solver_job_start", "solver_job_status", "solver_job_cancel", "julia_computation",
         "lean4_prove_certificate", "sympy_solve_equation", "sympy_simplify", "sympy_prime_analysis",
         "number_theory_advanced", "sequence_analyzer", "symbolic_calculus", "z3_prover", "z3_verify_theorem",
         "graph_theory"]

GROUPS: dict[str, dict] = {
    "sortnet": {
        "prefix": ("sortnet_",), "candidate_types": ["sorting_network"],
        "title": "Optimal sorting networks: fewer comparators (N=14..20) or depth 10 for N=18..20",
        "statement": ("Find a comparator network on N inputs that sorts every input and uses fewer comparators than the best "
                      "known network (size records: N=14: 51, 15: 56, 17: 71, 18: 77, 19: 85, 20: 91), or has depth 10 "
                      "for N=18, 19 or 20 (best known depth 11, lower bound 10)."),
        "schema": ('{"candidate_type": "sorting_network", "n": 18, "objective": "size" | "depth", '
                   '"comparators": [[i, j], ...]} (0-based, min goes to the smaller index; or "layers": [[[i,j],...],...])'),
    },
    "cages": {
        "prefix": ("cage(",), "candidate_types": ["cage_graph"],
        "title": "(k,g)-cages: smaller k-regular graphs of girth g",
        "statement": ("Find a k-regular graph of girth >= g with fewer vertices than the smallest known: (3,13): 272, "
                      "(3,14): 372, (4,9): 270, (4,10): 320, (5,7): 152, (6,7): 294."),
        "schema": '{"candidate_type": "cage_graph", "k": 3, "g": 13, "n": 270, "edges": [[u, v], ...]} (0-based)',
    },
    "qecc": {
        "prefix": ("QECC_d",), "candidate_types": ["stabilizer_code"],
        "title": "Qubit stabilizer codes beating Grassl's table",
        "statement": ("Find a qubit stabilizer code [[n,k,d]] with larger minimum distance than the best known: "
                      "[[14,3,5]] (known d=4, upper bound 5), [[21,9,5]] (known 4, upper 5), [[23,1,8]] (known 7, upper 9), "
                      "[[23,14,4]] (known 3, upper 4)."),
        "schema": ('{"candidate_type": "stabilizer_code", "n": 14, "k": 3, "stabilizers": ["XZZX...", ...]} '
                   '(exactly n-k independent commuting Pauli strings over IXYZ; the host computes d exactly)'),
    },
    "labs": {
        "prefix": ("LABS_E",), "candidate_types": ["labs_sequence"],
        "title": "Low-autocorrelation binary sequences (LABS): lower energy than the best known",
        "statement": ("Find a +-1 sequence of length N with sidelobe energy E = sum_k C_k^2 below the best known: "
                      "N=67: 241, 70: 295, 74: 341, 75: 329, 84: 430, 85: 414, 92: 498, 100: 578."),
        "schema": '{"candidate_type": "labs_sequence", "N": 74, "sequence": "+-+--..." (or "0110..." or a list of +-1)}',
    },
    "matmul": {
        "prefix": ("matmul_rank",), "candidate_types": ["matmul_scheme"],
        "title": "Exact matrix multiplication schemes of lower rank",
        "statement": ("Find an exact bilinear algorithm with fewer multiplications than the best known for: <2,4,5> over Z "
                      "(33; Q: 32), <3,3,6> over Z (42; Q: 40), <4,4,5> (Z/Q: 61, F2: 60), <4,5,5> (Z/Q: 76, F2: 73). "
                      "Rank is the same for every ordering of (m,k,n)."),
        "schema": ('{"candidate_type": "matmul_scheme", "m": 4, "k": 5, "n": 5, "field": "Z" | "Q" | "F2", '
                   '"U": r rows of m*k, "V": r rows of k*n, "W": r rows of m*n} with product t = (U[t].vec(A))*(V[t].vec(B)), '
                   'C[i][l] = sum_t W[t][i*n+l]*product_t, row-major indices (Q entries may be strings like "1/2")'),
    },
    "ca": {
        "prefix": ("CAN(",), "candidate_types": ["covering_array"],
        "title": "Covering arrays with fewer rows than Colbourn's tables",
        "statement": ("Find a covering array CA(N; t, k, v) with fewer rows than the best known: CAN(3,17,3) = 58 "
                      "(k=16 needs only 51), CAN(3,22,3) = 66, CAN(3,15,4) = 124, CAN(4,20,3) = 271."),
        "schema": '{"candidate_type": "covering_array", "t": 3, "k": 17, "v": 3, "rows": [[...k symbols in 0..v-1], ...]}',
    },
}

EMPHASES = {
    "constructions": "algebraic and symmetric constructions (you choose the groups, symmetries, lifts and codes)",
    "local": "local search and metaheuristics on full-size instances (you design moves, objectives and restarts)",
    "exact": "exact solving (SAT / CP-SAT / ILP) with your own encodings, symmetry breaking and decompositions",
}
CELLS = [
    ("sortnet-a-local", "sortnet", "local", 0.45),
    ("sortnet-b-exact", "sortnet", "exact", 0.40),
    ("cages-a-constructions", "cages", "constructions", 0.50),
    ("cages-b-local", "cages", "local", 0.45),
    ("qecc-a-constructions", "qecc", "constructions", 0.50),
    ("qecc-b-exact", "qecc", "exact", 0.40),
    ("labs-a-local", "labs", "local", 0.45),
    ("matmul-a-local", "matmul", "local", 0.45),
    ("matmul-b-exact", "matmul", "exact", 0.40),
    ("ca-a-constructions", "ca", "constructions", 0.50),
]


def _group_baselines(ginfo: dict) -> dict:
    return {k: v for k, v in V2_SOTA_BASELINES.items() if k.startswith(ginfo["prefix"])}


TOOL_MANUAL = """## TOOL MANUAL (checked on 2026-12-18)
W. WORKSPACE: {workspace} (persistent across cycles; sandbox experiments, tools and background jobs all read/write it).
   {seed_note}
S. SHARED FRONTIER BOARD ({board_path}) and witness directory ({witness_dir}) are shared with your teammates on the
   same problem. New verified witnesses from any teammate appear there: re-read them before starting a new line of work.
   Refuted families recorded by your team in this run accumulate on the board (dead_ends): read them before
   choosing a method. The published records you must beat are on the board under "sota_baselines".
A. `experiment`: Python {pyver} sandbox, own temporary working directory, {sbx_time} s wall, 1 CPU, {sbx_mem} MB RSS, no
   network, no subprocess/importlib/exec(/eval(/ctypes, no os.environ reads. Installed: ortools 9.15 (CP-SAT,
   num_workers=1), python-sat, z3, networkx 3.6, numpy 2.5, scipy 1.18 (HiGHS), highspy, sympy, mpmath.
   Keep stdout under 4,000 bytes. If a run reaches the time limit it is killed; what it already printed and the files in
   its working directory are kept, but stop and save your best state before the limit anyway.
   SAT TIME LIMITS: in this python-sat, cadical153/cadical195/kissat404/lingeling IGNORE interrupt(), so
   threading.Timer + solve_limited never stops them. Use `from core.sandbox_sat import solve;
   status, model = solve(clauses, solver="cadical195", time_limit=120)` (any solver, hard limit, status SAT/UNSAT/UNKNOWN),
   or glucose4/glucose42/minisat22 (these honour interrupt), or the sat_solve tool.
B. SUBMITTING A WITNESS (schema: {schema}). Any of these reaches the host verifier, which re-checks it from scratch:
   (1) write frontier_candidate.json in the experiment's own working directory (relative path);
   (2) print one line `FRONTIER_CANDIDATE_JSON: {{...}}` in an experiment;
   (3) write a file named frontier_candidate*.json directly in the workspace root (harvested after every action);
   (4) call frontier_verify with the candidate: a valid candidate is published too.
   The verdict (valid/value/sota_status or the violated constraint) is shown to you in the next cycle's outcome under
   `frontier_verification`. Record refuted or exhausted families as frontier_dead_end.json ({{"family": ..., "reason": ...}})
   in the working directory or the workspace root.
C. `run_scientific_tool` (domain "mathematics"; tool_input may be a JSON object or a JSON string):
   - sat_solve {{"clauses" | "cnf_path" | "dimacs", "cardinality": [...], "solver", "time_limit" <= 240, "max_models"}}:
     the solver now runs in a child process killed at time_limit (works for every solver); SAT models are re-checked.
   - cpsat_solve, milp_solve, graph_analyze (exact clique / independence numbers with witnesses, <= 600 vertices),
     smt_solve (SMT-LIB2), frontier_verify (exact host verdict; valid candidates are published).
   - solver_job_start {{"workspace": "{workspace}", "code": "<python>" | "script_path": "<workspace>/name.py",
     "wall_seconds" <= 14400, "name"}}: background search that keeps running while you think (1 CPU, <= 1536 MB, same
     safety policy as experiments). Up to 2 jobs at once per workspace. With script_path the file keeps its name.
     Its cwd is <workspace>/jobs/<job_id>; write checkpoints there; poll with solver_job_status, stop with solver_job_cancel.
     A job does not submit: write its result as frontier_candidate*.json in the workspace root or verify it with frontier_verify.
   - julia_computation: Julia 1.x code (about 1 s start-up). Use Julia syntax (double quotes for strings).
   - lean4_prove_certificate (core Lean; narrow Mathlib imports cost ~40 s; never `import Mathlib`), z3_prover,
     z3_verify_theorem, graph_theory, sympy_* , number_theory_advanced, sequence_analyzer, symbolic_calculus.
E. Literature: `research` (arXiv + Semantic Scholar, keywords) and `search_literature` (OpenAlex, Crossref, ...).
   A strict advance over the published bound is a CANDIDATE until a human priority check.
"""

CONTRACT = """A.M.Y COMBINATORIAL FRONTIER CAMPAIGN v3 ({cell} | team {group} | emphasis: {emphasis_name})
1. GOAL: {statement} Records to beat (published, checked 2026-12-18): {bound}. Matching a record is not progress.
2. METHOD IS YOURS. Your team-mates cover other emphases; yours is {emphasis}. This is a direction, not a recipe:
   choose concrete methods yourself, measure them, and switch when the data says so. Do not repeat refuted families
   (see the board's dead_ends); if you deliberately revisit one, say what is different.
   Long-studied records (sorting networks N<=16, LABS) resist plain search: prefer ideas with a reason to work.
3. HONESTY: ground every claim in experiment / tool IDs and host verdicts. A file you wrote is not a result until the
   host verdict says valid. Never name a file 'witness' or 'found' before that.
4. BUDGET: {max_cycles} cycles and about {wall_hours} h of wall clock. Prefer background jobs for anything longer than a
   few minutes. Call finish_session around cycle {finish_hint} with real IDs, the best verified value, dead ends and next steps.
5. PUBLICATION: write_paper only after a host-verified strict advance (NEW_SOTA_ADVANCE).
{tool_manual}"""


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _seed_group(gk: str, ginfo: dict, shared_root: Path) -> dict:
    missing = [t for t in ginfo["candidate_types"] if t not in OPEN_MATH_VERIFIERS]
    if missing:
        raise RuntimeError(f"host verifiers not registered for {missing}: install combinatorial_frontier_v2 first")
    gdir = shared_root / gk
    wdir = gdir / "witnesses"
    wdir.mkdir(parents=True, exist_ok=True)
    baselines = _group_baselines(ginfo)
    if not baselines:
        raise ValueError(f"no baselines for group {gk}")
    FrontierBoard(gdir / "frontier_board.json", sota_baselines=baselines)
    dfile = gdir / "team_dead_ends.json"
    dfile.write_text("[]\n", encoding="utf-8")
    return {"board_path": str(gdir / "frontier_board.json"), "witness_dir": str(wdir), "seeds": [],
            "dead_ends": 0, "dead_ends_file": str(dfile), "baselines": baselines}


def _seed_cell(cell_dir: Path, slug: str, subgoals: list[str]) -> None:
    mission = cell_dir / "data" / "missions" / slug
    mission.mkdir(parents=True, exist_ok=True)
    for sub in ("data/experiments", "data/execution_evidence", "data/skill_library", "logs", "reports", "papers",
                "sandbox/scripts", "workspace"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)
    now = time.time()
    goals = [{"id": uuid.uuid4().hex[:8], "description": t, "parent_id": None, "status": "active",
              "priority": round(max(0.55, 0.95 - 0.05 * i), 2), "created_at": now, "completed_at": None,
              "retired_at": None, "retirement_reason": "", "depth": 1, "result": "", "attempts": 0, "max_attempts": 10}
             for i, t in enumerate(subgoals)]
    (mission / "goal_stack.json").write_text(json.dumps({"mission_id": None, "mission_goal": "", "subgoals": goals},
                                                        indent=2, ensure_ascii=False), encoding="utf-8")


SOURCE_DIRS = ["core", "cognition", "memory", "senses", "skills", "sandbox", "communication", "evolution", "atlas/app"]


def source_manifest() -> dict:
    files = {}
    for d in SOURCE_DIRS:
        base = ROOT / d
        if base.is_dir():
            for p in sorted(base.rglob("*.py")):
                if "__pycache__" not in p.parts:
                    files[str(p.relative_to(ROOT))] = _sha(p.read_bytes())
    for f in ("amy.py", "config.yaml", "scripts/run/launch_combinatorial_v3_pass.py"):
        if (ROOT / f).is_file():
            files[f] = _sha((ROOT / f).read_bytes())
    tree = _sha(json.dumps(files, sort_keys=True).encode())
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"tree_sha256": tree, "files": len(files), "git_head": git, "per_file": files}


def prepare_campaign(campaign_dir: Path, *, max_cycles: int, sbx_time: int, sbx_mem: int, llm_timeout: int,
                     wall_timeout: int, cells_filter: list[str] | None) -> dict:
    campaign_dir = campaign_dir.resolve()
    for req in (VENV_PYTHON, AMY_ENTRY, ROOT / "core" / "frontier_board.py", ROOT / "core" / "sandbox_sat.py"):
        if not req.exists():
            raise FileNotFoundError(f"required runtime file missing: {req}")
    campaign_dir.mkdir(parents=True, exist_ok=False)
    src = source_manifest()
    (campaign_dir / "source_manifest_at_launch.json").write_text(json.dumps(src, indent=1) + "\n", encoding="utf-8")
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    pyver = subprocess.run([str(VENV_PYTHON), "-c", "import sys;print(sys.version.split()[0])"],
                           capture_output=True, text=True, check=True).stdout.strip()
    shared_root = campaign_dir / "shared_frontiers"
    groups = {gk: _seed_group(gk, g, shared_root) for gk, g in GROUPS.items()}
    selected = [c for c in CELLS if not cells_filter or c[0] in cells_filter]
    if not selected:
        raise ValueError("no cells selected")
    manifest = []
    for cell, gk, emph, temp in selected:
        g, sg = GROUPS[gk], groups[gk]
        bound = "; ".join(f"{t} {'<=' if 'upper' in b else '>='} {b.get('upper', b.get('lower'))}"
                          for t, b in sg["baselines"].items())
        cell_dir = campaign_dir / cell
        cell_dir.mkdir()
        subgoals = [
            f"Read the shared board ({sg['board_path']}), pick one or two concrete targets from its sota_baselines and say why.",
            "Build a small known-valid object (e.g. a standard construction below the record) and check frontier_verify accepts it, "
            "so your output format is right before long searches.",
            f"Pursue your emphasis ({EMPHASES[emph]}) with methods you choose; measure, keep the best state, record refuted families.",
            "Submit every witness that beats a published record (strictly) and report the best verified values at the end.",
        ]
        _seed_cell(cell_dir, f"{gk}-{emph}", subgoals)
        workspace = cell_dir / "workspace"
        seed_note = (f"This problem family is new to A.M.Y: no seeds. Verified witnesses of your team appear in "
                     f"{sg['witness_dir']}. Candidate types for your team: {', '.join(g['candidate_types'])}.")
        manual = TOOL_MANUAL.format(workspace=workspace, seed_note=seed_note, board_path=sg["board_path"],
                                    witness_dir=sg["witness_dir"], dead_ends_file=sg["dead_ends_file"], pyver=pyver,
                                    sbx_time=sbx_time, sbx_mem=sbx_mem, schema=g["schema"])
        contract = CONTRACT.format(cell=cell, group=gk, emphasis_name=emph, emphasis=EMPHASES[emph],
                                   statement=g["statement"], bound=bound, max_cycles=max_cycles,
                                   wall_hours=round(wall_timeout / 3600, 1), finish_hint=max(1, max_cycles - 3),
                                   tool_manual=manual)
        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {"goal": f"{g['statement']} Records to beat: {bound}. Schema: {g['schema']}.",
                          "description": f"{g['title']} ({emph})", "urgency": "high"}
        cfg["llm"].update({"provider": "ollama_cloud", "base_url": "https://ollama.com/api", "max_concurrency": 1,
                           "total_timeout": llm_timeout, "read_timeout": llm_timeout,
                           "tool_observation_mode": "certified_summary", "experiment_receipt_context": True,
                           "stream_transport": True, "first_byte_timeout": 300, "idle_timeout": 180,
                           "max_attempts": 4, "retry_backoff_seconds": 5})
        cfg["llm"]["reasoner"] = {"model": MODEL_NAME, "temperature": temp, "max_tokens": 131072,
                                  "recovery_max_tokens": 32768, "code_gen_max_tokens": 32768, "num_ctx": 1048576, "think": "max"}
        cfg["llm"]["fast"] = {"model": MODEL_NAME, "temperature": 0.35, "max_tokens": 32768, "num_ctx": 1048576, "think": "max"}
        cfg["llm"]["reflection"] = {"max_tokens": 65536, "think": "max"}
        cfg["atlas"] = {"model": MODEL_NAME, "peer_review_timeout_seconds": 600}
        cfg["heartbeat"] = {
            "cell_id": cell, "inject_scientific_tool_schemas": True, "allowed_scientific_tools": TOOLS,
            "allowed_actions": ACTIONS, "operating_contract": contract,
            "frontier_board_path": sg["board_path"],
            "sota_baselines": sg["baselines"],
            "workspace_dir": str(workspace),
            "stagnation_pivot_cycles": 4, "max_cycles": max_cycles, "base_interval_seconds": 1,
            "focused_interval_seconds": 1, "idle_interval_seconds": 2, "max_cycles_before_reflection": 5,
            "memory_checkpoint_interval": 5, "continuous_mission": False, "require_tool_certificate": False,
            "require_session_synthesis_validation": False, "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24, "experiment_receipt_projection": "legacy",
        }
        cfg["evidence"] = {"enabled": True, "root": "./data/execution_evidence", "provenance_per_run": False,
                           "additional_sources": [str(ROOT / p) for p in (
                               "core/sota_seeds/open_math_frontier.py", "core/sota_seeds/combinatorial_frontier_v2.py",
                               "core/frontier_board.py", "core/sandbox_sat.py",
                               "atlas/app/math_solver_runner.py", "atlas/app/math_solver_tools.py",
                               "scripts/run/launch_combinatorial_v3_pass.py")]}
        cfg["memory"].update({"namespace_by_mission": True, "mission_namespace": f"{gk}-{emph}",
                              "mission_memory_root": "./data/missions", "vector_db_path": "./data/chromadb",
                              "knowledge_graph_path": "./data/knowledge_graph.json",
                              "episodic_log_path": "./data/episodic_memory.jsonl",
                              "max_episodic_before_consolidation": 1000, "belief_confidence_threshold": 0.3})
        cfg["skills"] = {"library_path": "./data/skill_library", "max_retrieval": 5, "use_embedding_recall": False}
        cfg["research"] = {"max_papers_per_search": 8, "sources": ["arxiv", "semantic_scholar"], "download_pdfs": False}
        cfg["curiosity"] = {"epistemic_weight": 0.85, "surprise_threshold": 0.45, "novelty_decay": 0.95}
        cfg["communication"] = {"method": "file", "breakthrough_threshold": 0.55, "report_path": "./reports/",
                                "max_reports_per_day": 10}
        cfg["sandbox"] = {"enabled": True, "use_docker": False, "require_isolation": False, "allow_network": False,
                          "allow_subprocess": False, "max_execution_time": sbx_time, "max_cpu_workers": 1,
                          "max_memory_mb": sbx_mem, "allowed_languages": ["python"]}
        cfg["logging"] = {"level": "INFO", "thought_log_path": "./logs/stream_of_consciousness.jsonl",
                          "action_log_path": "./logs/actions.jsonl"}
        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        (cell_dir / "config.yaml").write_bytes(cfg_bytes)
        manifest.append({"cell": cell, "group": gk, "emphasis": emph, "cell_dir": str(cell_dir),
                         "config_path": str(cell_dir / "config.yaml"), "config_sha256": _sha(cfg_bytes),
                         "workspace": str(workspace), "board_path": sg["board_path"]})
    plan = {"schema": SCHEMA, "created_utc": datetime.now(timezone.utc).isoformat(), "model": MODEL_NAME, "think": "max",
            "max_cycles": max_cycles, "sandbox_time_seconds": sbx_time, "sandbox_memory_mb": sbx_mem,
            "llm_timeout_seconds": llm_timeout, "wall_timeout_seconds": wall_timeout,
            "source_tree_sha256_at_launch": src["tree_sha256"], "git_head": src["git_head"],
            "groups": groups, "cells": manifest}
    (campaign_dir / "campaign_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return plan


def _seal_root(cell_dir: Path) -> dict:
    runs = sorted((cell_dir / "data" / "execution_evidence").glob("run_*"))
    if not runs:
        return {"sealed": False}
    seal = runs[-1] / "seal.json"
    if not seal.is_file():
        return {"sealed": False, "run": runs[-1].name}
    data = json.loads(seal.read_text(encoding="utf-8"))
    return {"sealed": True, "run": runs[-1].name, "root_sha256": data.get("root_sha256") or data.get("merkle_root"),
            "seal_sha256": _sha(seal.read_bytes())}


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int, stagger_s: int) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    run_path = campaign_dir / "campaign_run.json"
    manifest_path = campaign_dir / "campaign_manifest.jsonl"
    if run_path.exists():
        raise FileExistsError("campaign already started")
    env = dict(os.environ)
    env.update({"PYTHONPATH": str(ROOT), "AMY_MAX_CONCURRENT_LLM_CALLS": "1", "PYTHONUNBUFFERED": "1",
                "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                "VECLIB_MAXIMUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
                "AMY_USE_LLM_ENHANCER": "1", "AMY_USE_LLM_JUDGE": "1", "AMY_USE_EVOLUTION": "1",
                "AMY_USE_LLM_METAREVIEW": "1", "AMY_PUBLICATION_LITERATURE_AUDIT": "1",
                "AMY_ENHANCER_MODEL": MODEL_NAME, "AMY_RANKING_MODEL": MODEL_NAME, "AMY_EVOLUTION_MODEL": MODEL_NAME})
    state = {"schema": SCHEMA + ".run", "started_utc": datetime.now(timezone.utc).isoformat(),
             "wall_timeout_seconds": wall_timeout_s, "grace_seconds": grace_s, "stagger_seconds": stagger_s,
             "status": "running", "timeout_triggered": False, "cells": {}}

    def save() -> None:
        tmp = run_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, run_path)

    def append_manifest(entry: dict) -> None:
        with manifest_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")

    append_manifest({"event": "launch", "utc": state["started_utc"], "source_tree_sha256": plan["source_tree_sha256_at_launch"],
                     "plan_sha256": _sha((campaign_dir / "campaign_plan.json").read_bytes())})
    children = []
    for i, info in enumerate(plan["cells"]):
        if i and stagger_s:
            await asyncio.sleep(stagger_s)
        cell_dir = Path(info["cell_dir"])
        with (cell_dir / "amy_stdout.log").open("wb") as log_file:
            proc = await asyncio.create_subprocess_exec(str(VENV_PYTHON), "-B", str(AMY_ENTRY), "--config",
                                                        info["config_path"], cwd=str(cell_dir), env=env,
                                                        stdout=log_file, stderr=subprocess.STDOUT)
        children.append((info["cell"], cell_dir, proc))
        state["cells"][info["cell"]] = {"pid": proc.pid, "exit_code": None, "stopped_by": None,
                                        "started_utc": datetime.now(timezone.utc).isoformat(), "finished_utc": None}
        save()

    async def wait_one(cell: str, cell_dir: Path, proc) -> None:
        rc = await proc.wait()
        rec = state["cells"][cell]
        rec.update({"exit_code": rc, "stopped_by": rec["stopped_by"] or "self",
                    "finished_utc": datetime.now(timezone.utc).isoformat()})
        save()
        append_manifest({"event": "cell_exit", "cell": cell, "utc": rec["finished_utc"], "exit_code": rc,
                         "stopped_by": rec["stopped_by"], **_seal_root(cell_dir)})
        print(f"[{datetime.now(timezone.utc):%H:%M:%SZ}] {cell} exited rc={rc} stopped_by={rec['stopped_by']}", flush=True)

    waiters = [asyncio.create_task(wait_one(c, d, p)) for c, d, p in children]
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass
    stop_task = asyncio.create_task(stop_event.wait())
    all_done = asyncio.gather(*waiters)
    await asyncio.wait([all_done, stop_task], timeout=wall_timeout_s, return_when=asyncio.FIRST_COMPLETED)
    pending = {w for w in waiters if not w.done()}
    if pending:
        reason = "launcher_signal" if stop_event.is_set() else "wall_timeout"
        state["timeout_triggered"] = reason == "wall_timeout"
        state["stopped_by_signal"] = reason == "launcher_signal"
        for cell, _, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = f"{reason}_sigterm"
                proc.send_signal(signal.SIGTERM)
        save()
        done, pending = await asyncio.wait(pending, timeout=grace_s)
        for cell, _, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = f"{reason}_sigkill"
                proc.kill()
        if pending:
            await asyncio.wait(pending)
    stop_task.cancel()
    # stop any background job still running in this campaign's workspaces
    for info in plan["cells"]:
        jobs = Path(info["workspace"]) / "jobs"
        if jobs.is_dir():
            for jd in jobs.iterdir():
                if jd.is_dir() and not (jd / "exit_code").exists():
                    (jd / "cancel").write_text("campaign finished", encoding="utf-8")
    end_src = source_manifest()
    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    state["status"] = "completed"
    state["source_unchanged_during_run"] = end_src["tree_sha256"] == plan["source_tree_sha256_at_launch"]
    save()
    append_manifest({"event": "finish", "utc": state["finished_utc"], "source_tree_sha256": end_src["tree_sha256"],
                     "source_unchanged_during_run": state["source_unchanged_during_run"]})
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign-dir", required=True, type=Path)
    ap.add_argument("--max-cycles", type=int, default=55)
    ap.add_argument("--wall-timeout", type=int, default=36000)
    ap.add_argument("--grace-seconds", type=int, default=960)
    ap.add_argument("--stagger-seconds", type=int, default=30)
    ap.add_argument("--sandbox-seconds", type=int, default=900)
    ap.add_argument("--sandbox-memory-mb", type=int, default=1280)
    ap.add_argument("--llm-timeout", type=int, default=900)
    ap.add_argument("--cells", nargs="*", default=None)
    ap.add_argument("--prepare-only", action="store_true")
    args = ap.parse_args()
    if not (args.campaign_dir / "campaign_plan.json").exists():
        if args.campaign_dir.exists():
            raise SystemExit(f"{args.campaign_dir} exists without campaign_plan.json: remove it first")
        plan = prepare_campaign(args.campaign_dir, max_cycles=args.max_cycles, sbx_time=args.sandbox_seconds,
                                sbx_mem=args.sandbox_memory_mb, llm_timeout=args.llm_timeout,
                                wall_timeout=args.wall_timeout, cells_filter=args.cells)
        print(f"Prepared {len(plan['cells'])} cells in {args.campaign_dir}", flush=True)
    if args.prepare_only:
        return 0
    state = asyncio.run(run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds,
                                     stagger_s=args.stagger_seconds))
    print(json.dumps({"status": state["status"], "source_unchanged_during_run": state.get("source_unchanged_during_run"),
                      "cells": {c: {k: v[k] for k in ("exit_code", "stopped_by")} for c, v in state["cells"].items()}},
                     indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
