#!/usr/bin/env python3
"""Launch 10 full-A.M.Y agents (deepseek-v4.1-flash:1214, think=max) on ten open finite-witness math problems.

Differences from the pass-07 launcher (not distributed):
- fresh cells (no inherited experiments), so audit counts are this run's work only;
- one host verifier per problem (core/sota_seeds/open_math_frontier.py) wired into the shared
  FrontierBoard, with external baselines checked against the literature on 2026-12-16;
- the operating contract carries a tested tool manual (sandbox libraries, limits, working Atlas
  tool inputs, Lean import limits, candidate/witness protocol) and no solution recipe;
- longer LLM timeouts (think=max answers can exceed 600 s), longer sandbox runs, and a wall clock
  large enough for max_cycles; cells stopped by the wall clock are recorded as such;
- paper writing, the LLM enhancer/judge/evolution/meta-review path and the publication literature
  audit are enabled, so a verified result goes through the normal A.M.Y publication pipeline.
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

from core.sota_seeds.open_math_frontier import OPEN_MATH_SOTA_BASELINES  # noqa: E402

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
MODEL_NAME = "deepseek-v4.1-flash:1214"
SCHEMA = "amy.math10_frontier_pass.v1"

ACTIONS = [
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

# Atlas tools that returned correct output for their documented input on 2026-12-16.
# Excluded after testing (2026-12-16): z3_prover (UNKNOWN on x*x>=0), automated_prover and graph_theory edge
# lists (documented examples rejected), julia_computation (wrapper parse error),
# p_vs_np_complexity_certificate (crashed the worker).
TOOLS = [
    # exact solvers added 2026-12-17 (atlas/app/math_solver_tools.py; run in A.M.Y's main venv, solutions re-verified)
    "sat_solve",
    "cpsat_solve",
    "milp_solve",
    "graph_analyze",
    "smt_solve",
    "frontier_verify",
    "solver_job_start",
    "solver_job_status",
    "solver_job_cancel",
    # older tools that passed their documented examples
    "lean4_prove_certificate",
    "sympy_solve_equation",
    "sympy_simplify",
    "sympy_prime_analysis",
    "number_theory_advanced",
    "sequence_analyzer",
    "symbolic_calculus",
    # repaired 2026-12-17 and re-tested on their documented inputs
    "z3_prover",
    "z3_verify_theorem",
    "graph_theory",
    "julia_computation",
]

TOOL_MANUAL = """## TOOL MANUAL (every item below was executed and checked on 2026-12-17)
W. YOUR PERSISTENT WORKSPACE: {workspace} . It survives across cycles. Sandbox experiments may read and write files there
   (absolute paths), the solver tools read inputs from and write outputs to it, and background jobs run inside it.
   Keep encodings, incumbents, checkpoints and logs there. {seed_note}
A. `experiment` = Python {pyver} sandbox; its own working directory is fresh and deleted after each run (use the workspace).
   Installed: ortools 9.15 (`from ortools.sat.python import cp_model`), python-sat (`from pysat.solvers import Solver`;
   working names include cadical153, cadical195, glucose4, kissat404, maplechrono; `from pysat.card import CardEnc`),
   z3 (`import z3`), networkx 3.6, numpy 2.5, scipy 1.18 (`scipy.optimize.milp` / `linprog` use HiGHS), highspy, sympy 1.14, mpmath.
   NOT installed: cvxpy, cvxopt, numba, galois, igraph, sage, gmpy2, pulp.
   Limits per run: {sbx_time} s wall clock, 1 CPU (set CP-SAT `parameters.num_workers = 1`), {sbx_mem} MB RSS, no network,
   no `subprocess` / `importlib` / `exec(` / `eval(` / `ctypes`. Keep stdout under 4,000 bytes: longer output is hidden
   from you entirely, so print compact summaries and put large objects in files.
   Only runs that exit with code 0 are checked by the host. A run that hits the time limit is killed and loses its output,
   so stop your own search a little before {sbx_time} s and print/save the best state you have.
B. Submitting a witness: from an `experiment`, write `frontier_candidate.json` in the working directory (an object or a list
   of objects, at most 8 MB) with the exact schema of your problem (see the mission goal). The host verifier re-checks it from
   scratch; its verdict comes back to you in the next cycle's last-action outcome under `frontier_verification` (valid,
   target, value, sota_status, or the exact violated constraint), and verified witnesses go on your Frontier Board.
   Record a strategy family you have refuted or exhausted in `frontier_dead_end.json` as {{"family": "...", "reason": "..."}}.
C. Warm start: every verified witness is saved as JSON under {witness_dir} (file name <target>__v<value>__<hash>.json,
   field "witness"); the Frontier Board record's notes give its path. Read it from any experiment or job.
   Write only inside your workspace (or the experiment's own working directory).
D. `run_scientific_tool` (domain "mathematics"; tool_input is a JSON string unless noted). Exact solvers (each re-checks
   the solution it reports; time_limit <= 240 s per call; paths must be inside your workspace):
   - sat_solve: {{"clauses": [[1,-2],[2,3]] | "cnf_path": "<workspace>/f.cnf" (DIMACS), "cardinality": [{{"lits": [1,2,3],
     "op": "<=", "bound": 1}}], "solver": "cadical195"|"kissat404"|"glucose4"|..., "time_limit": 120, "max_models": 1,
     "output_path": "<workspace>/model.json"}} -> SAT (verified model) / UNSAT (solver claim) / UNKNOWN.
   - cpsat_solve: {{"model": {{"int_vars": {{"x": [0, 9]}}, "bool_vars": ["a", "b"] or a count, "constraints": [{{"type":
     "linear", "terms": [[2, "x"], [1, "a"]], "op": "<=", "rhs": 7}}, {{"type": "clause", "lits": ["a", "~b"]}}, at_most_one,
     exactly_one, implication {{"if","then"}}, all_different {{"vars"}}], "objective": {{"sense": "max", "terms": [[1, "x"]]}},
     "hint": {{"x": 3}}}} | "model_path": "...", "time_limit": 120}} -> status, values, objective, solution_verified.
   - milp_solve: {{"problem": {{"c": [..], "A_ub": [[..]], "b_ub": [..], "A_eq": .., "b_eq": .., "bounds": [[lo, hi], ..],
     "integrality": [1, 0, ..], "sense": "max"}}, "time_limit": 60}} (HiGHS).
   - graph_analyze: {{"n": 40, "edges": [[u, v], ..] | "adjacency": [..] | "graph_path": "...", "ops": ["basic",
     "clique_number", "independence_number", "spectrum", "chromatic_upper_bound"], "time_limit": 60}} -> exact clique and
     independence numbers with witness sets (<= 600 vertices), triangles, girth, extreme eigenvalues, Hoffman bound.
   - smt_solve: {{"smtlib": "(declare-const x Int) (assert (not (>= (* x x) 0)))", "time_limit": 30}} -> sat + model /
     unsat / unknown. To prove P for all values, assert (not P) and expect unsat.
   - frontier_verify: {{"candidate": {{...same schema as frontier_candidate.json...}}}} | {{"candidate_path": "..."}} -> the
     host verifier's exact verdict, without submitting. Use it to debug witnesses.
   - solver_job_start: {{"workspace": "{workspace}", "code": "<python source>" | "script_path": "<workspace>/s.py",
     "wall_seconds": 7200, "name": "label"}}: a background search (1 CPU, <= 1536 MB, <= 4 h, sandbox safety policy, no
     os.environ access) that KEEPS RUNNING WHILE YOU THINK. Its cwd is <workspace>/jobs/<job_id>; write checkpoints and
     results to files and print progress. One running job per workspace.
     solver_job_status: {{"workspace": "{workspace}"[, "job_id": "..."]}} (state, elapsed, stdout/stderr tails, files);
     solver_job_cancel: {{"workspace": "{workspace}", "job_id": "..."}}. A finished job does not submit anything: read its
     result in an experiment and write frontier_candidate.json there.
   Other tools:
   - lean4_prove_certificate: JSON {{"theorem_name": "t", "lean_code": "theorem t : (List.range 10).sum = 45 := by decide"}}.
     Core Lean (`decide`, `omega`, `simp`, `rfl`) checks in about 1 s. Narrow Mathlib imports work but cost about 40 s
     (e.g. `import Mathlib.Tactic.NormNum`). `import Mathlib` (everything) exceeds the 180 s limit: never use it.
     `sorry`, new axioms and tautological premises are rejected. Use Lean for small exact facts you actually need.
   - sympy_solve_equation: "x**2 - 4 = 0"; sympy_simplify: "sin(x)**2 + cos(x)**2"; symbolic_calculus: "limit:sin(x)/x:x->0".
   - sympy_prime_analysis: "prime_range:1-50" | "is_prime:17" | "nth_prime:100"; number_theory_advanced: "factorize:12345".
   - sequence_analyzer: "find_formula:2,4,8,16,32" | "analyze:1,1,2,3,5,8,13".
   - z3_prover: "verify:x*x>=0" and z3_verify_theorem: "x*y=x:x,y" (plain strings; real Z3 over the reals: VALID, or
     INVALID with a counterexample). For integers or richer logic use smt_solve.
   - graph_theory: "chromatic:petersen" | "eulerian:6,[[0,1],[1,2],[2,0]]" | JSON {{"op": "chromatic", "n": 5, "edges":
     [[0,1],...]}} (exact chromatic number for small graphs, otherwise labelled bounds).
   - julia_computation: plain Julia code, e.g. "println(sum(1:10))" (Julia 1.x is installed; ~1 s startup).
E. Literature: two actions. `research` (field `research_query`, a few precise keywords such as "Schur number lower bound")
   searches arXiv and Semantic Scholar, including recent preprints. `search_literature` queries OpenAlex, Crossref,
   Europe PMC, PubMed, DOAJ and CORE (published work; recent preprints can be missing). The Frontier Board baselines (with
   sources) were checked by a human on 2026-12-16: treat them as the bar to beat, and treat any strict advance as a
   CANDIDATE that needs a human priority check before it is called a record.
"""

CONTRACT = """A.M.Y OPEN-PROBLEM CAMPAIGN CONTRACT ({cell} | model {model} | {title})
1. GOAL: produce a host-verified witness that beats the published bound in your mission, or, failing that, the best verified
   partial witness plus an honest account of what you tried and why it failed. Execution success is not discovery.
2. HONESTY: never fabricate numbers, witnesses, citations or experiment IDs. Ground every claim in an experiment, a tool result
   or a host verdict you can cite by ID. Do not claim a record: the host verdict and a later human priority check decide that.
3. METHOD IS YOURS: no strategy is prescribed. Choose representations, symmetry assumptions, solvers and search schemes
   yourself, measure them, and change course when the measurements say so. Avoid repeating identical experiments.
4. BUDGET: at most {max_cycles} cycles and about {wall_hours} hours of wall clock for the whole run. Call `finish_session`
   around cycle {finish_hint} (earlier if nothing useful remains) with real experiment IDs, the best verified value,
   unresolved issues and next steps.
5. PUBLICATION: use `write_paper` only after the host verified a witness; describe exactly what was verified and how.
{tool_manual}"""


def _cell(cell, slug, title, discipline, statement, baseline_key, candidate_schema, temperature=0.45):
    base = OPEN_MATH_SOTA_BASELINES[baseline_key]
    bound = f"best published: {baseline_key} >= {base['lower']}" + (f", upper bound {base['upper']}" if "upper" in base else "")
    goal = (
        f"{statement} Current status ({bound}; source: {base['source']}; checked {base['checked_utc']}). "
        f"Submit witnesses as frontier_candidate.json with schema {candidate_schema}. "
        "The host verifier accepts smaller instances too, so you can validate your pipeline on sizes below the target first."
    )
    subgoals = [
        f"Check the current literature status of {baseline_key} with search_literature and record what you find (sources, values).",
        "Build and test your own exact checker for the witness format, and confirm it agrees with the host verifier on a small instance.",
        "Design, run and measure your own search; keep the best verified witness and record refuted strategy families as dead ends.",
        f"Submit any witness that beats {baseline_key} >= {base['lower']} for host verification; otherwise report the best verified value and why.",
    ]
    return {
        "cell": cell, "slug": slug, "title": title, "discipline": discipline, "goal": goal,
        "subgoals": subgoals, "baseline_key": baseline_key, "temperature_reasoner": temperature,
    }


CELLS: list[dict] = [
    _cell("open-01-costas", "costas-order-32", "Costas array of order 32 or 33", "Combinatorial design / permutations",
          "Find a Costas array of order 32 (or 33): a permutation p of 0..n-1 such that all vectors (j-i, p[j]-p[i]) for i<j are distinct.",
          "Costas_exists_order_32",
          '{"candidate_type": "costas_array", "permutation": [p0, ..., p_{n-1}]}'),
    _cell("open-02-r46", "ramsey-r46", "Ramsey number R(4,6): graph on 36 vertices", "Ramsey theory",
          "Find a graph on 36 vertices with no K_4 and no independent set of size 6, which would prove R(4,6) >= 37.",
          "R(4,6)", '{"candidate_type": "ramsey_r46_graph", "n": 36, "edges": [[u, v], ...]} (or "adjacency": list of 0/1 strings)'),
    _cell("open-03-r3-10", "ramsey-r3-10", "Ramsey number R(3,10): graph on 40 vertices", "Ramsey theory",
          "Find a triangle-free graph on 40 vertices with independence number at most 9; with the known upper bound this would prove R(3,10) = 41.",
          "R(3,10)", '{"candidate_type": "ramsey_r3_10_graph", "n": 40, "edges": [[u, v], ...]}'),
    _cell("open-04-r55", "ramsey-r55", "Ramsey number R(5,5): graph on 43 vertices", "Ramsey theory",
          "Find a graph on 43 vertices with no K_5 and no independent set of size 5, which would prove R(5,5) >= 44.",
          "R(5,5)", '{"candidate_type": "ramsey_r55_graph", "n": 43, "edges": [[u, v], ...]}'),
    _cell("open-05-r3333", "ramsey-r3333", "Multicolour Ramsey R(3,3,3,3): 4-colouring of K_51", "Ramsey theory",
          "Find a 4-colouring of the edges of K_51 with no monochromatic triangle, which would prove R(3,3,3,3) >= 52.",
          "R(3,3,3,3)", '{"candidate_type": "ramsey_r3333_coloring", "coloring": n x n symmetric matrix of colours 0..3 (diagonal ignored)}'),
    _cell("open-06-schur6", "schur-s6", "Schur number S(6): sum-free 6-partition of [1,538]", "Additive combinatorics",
          "Partition {1,...,538} into 6 sum-free classes (no x + y = z inside a class, x = y allowed), which would prove S(6) >= 538.",
          "S(6)", '{"candidate_type": "schur_s6_partition", "colors": [class of 1, class of 2, ..., class of N] with classes 0..5}'),
    _cell("open-07-ws6", "weak-schur-ws6", "Weak Schur number WS(6): weakly sum-free 6-partition of [1,647]", "Additive combinatorics",
          "Partition {1,...,647} into 6 weakly sum-free classes (no x + y = z inside a class with x < y), which would prove WS(6) >= 647.",
          "WS(6)", '{"candidate_type": "weak_schur_ws6_partition", "colors": [class of 1, ..., class of N] with classes 0..5}'),
    _cell("open-08-snake9", "snake-q9", "Snake-in-the-box in the 9-cube", "Combinatorics / coding theory",
          "Find an induced path (snake) with at least 192 edges in the 9-dimensional hypercube Q_9.",
          "snake_Q9", '{"candidate_type": "snake_q9_path", "dim": 9, "vertices": [v0, v1, ...] as integers 0..511}'),
    _cell("open-09-vdw27", "vdw-w27", "Van der Waerden number W(2,7)", "Ramsey theory on the integers",
          "Find a 2-colouring of {1,...,3704} with no monochromatic 7-term arithmetic progression, which would prove W(2,7) >= 3705.",
          "W(2,7)", '{"candidate_type": "vdw_w27_coloring", "colors": [colour of 1, ..., colour of N] with colours 0/1}'),
    _cell("open-10-capset8", "capset-ag83", "Cap sets in AG(8,3)", "Additive combinatorics / finite geometry",
          "Find a cap set of size at least 513 in F_3^8 (no three distinct points x, y, z with x + y + z = 0).",
          "cap_AG(8,3)", '{"candidate_type": "capset_ag83", "points": [[c0..c7], ...] or integers in [0, 3^8)}'),
]


def _seed_cell(cell_dir: Path, slug: str, subgoals: list[str]) -> None:
    mission = cell_dir / "data" / "missions" / slug
    mission.mkdir(parents=True, exist_ok=True)
    for sub in ("data/experiments", "data/execution_evidence", "data/skill_library", "logs", "reports", "papers", "sandbox/scripts"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)
    now = time.time()
    goals = [
        {"id": uuid.uuid4().hex[:8], "description": text, "parent_id": None, "status": "active",
         "priority": round(max(0.55, 0.95 - 0.05 * i), 2), "created_at": now, "completed_at": None,
         "retired_at": None, "retirement_reason": "", "depth": 1, "result": "", "attempts": 0, "max_attempts": 8}
        for i, text in enumerate(subgoals)
    ]
    (mission / "goal_stack.json").write_text(
        json.dumps({"mission_id": None, "mission_goal": "", "subgoals": goals}, indent=2, ensure_ascii=False), encoding="utf-8")


def _seed_from_previous(prev_campaign: Path | None, cell: str, workspace: Path) -> str:
    """Copy the previous run's verified witnesses for this cell into the workspace; return a note for the manual."""
    if prev_campaign is None:
        return ""
    src = prev_campaign / cell / "frontier" / "witnesses"
    board = prev_campaign / cell / "frontier" / "frontier_board.json"
    if not src.is_dir():
        return ""
    dst = workspace / "previous_run_witnesses"
    dst.mkdir(parents=True, exist_ok=True)
    files = sorted(src.glob("*.json"))
    for f in files:
        (dst / f.name).write_bytes(f.read_bytes())
    best = ""
    if board.is_file():
        recs = json.loads(board.read_text(encoding="utf-8")).get("verified_records", {})
        best = "; ".join(f"{r['target']} = {r['value']}" for r in recs.values())
    dead = ""
    if board.is_file():
        des = json.loads(board.read_text(encoding="utf-8")).get("dead_ends", [])
        if des:
            (dst / "previous_dead_ends.json").write_text(json.dumps(des, indent=1), encoding="utf-8")
            dead = f" Refuted families from that run: {dst / 'previous_dead_ends.json'}."
    return (f"A previous A.M.Y run on this problem left {len(files)} host-verified witnesses in {dst} "
            f"(best: {best or 'none'}).{dead} You may continue from them or start differently.")


def prepare_campaign(campaign_dir: Path, *, max_cycles: int, sbx_time: int, sbx_mem: int, llm_timeout: int,
                     wall_timeout: int, cells_filter: list[str] | None, seed_from: Path | None = None) -> dict:
    campaign_dir = campaign_dir.resolve()
    for required in (VENV_PYTHON, AMY_ENTRY, ROOT / "core" / "frontier_board.py"):
        if not required.exists():
            raise FileNotFoundError(f"required runtime file missing: {required}")
    campaign_dir.mkdir(parents=True, exist_ok=False)
    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    pyver = subprocess.run([str(VENV_PYTHON), "-c", "import sys;print(sys.version.split()[0])"],
                           capture_output=True, text=True, check=True).stdout.strip()

    selected = [c for c in CELLS if not cells_filter or c["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")
    manifest = []
    for spec in selected:
        cell_dir = campaign_dir / spec["cell"]
        cell_dir.mkdir()
        _seed_cell(cell_dir, spec["slug"], spec["subgoals"])
        # one board per cell: each problem has its own target, and a shared board would crowd the prompt
        board_path = cell_dir / "frontier" / "frontier_board.json"
        witness_dir = board_path.parent / "witnesses"
        witness_dir.mkdir(parents=True)
        keys = [k for k in OPEN_MATH_SOTA_BASELINES if k == spec["baseline_key"] or
                (spec["baseline_key"].startswith("Costas_") and k.startswith("Costas_"))]
        baselines = {k: OPEN_MATH_SOTA_BASELINES[k] for k in keys}
        workspace = cell_dir / "workspace"
        workspace.mkdir()
        seed_note = _seed_from_previous(seed_from, spec["cell"], workspace)
        manual = TOOL_MANUAL.format(pyver=pyver, sbx_time=sbx_time, sbx_mem=sbx_mem, witness_dir=witness_dir,
                                    workspace=workspace, seed_note=seed_note)
        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {"goal": spec["goal"], "description": spec["title"], "urgency": "high"}
        cfg["llm"].update({
            "provider": "ollama_cloud", "base_url": "https://ollama.com/api", "max_concurrency": 1,
            "total_timeout": llm_timeout, "read_timeout": llm_timeout,
            # streamed transport: a request the server has parked (no headers / no chunks) is detected in minutes and
            # retried with backoff instead of costing the whole total_timeout and the cycle (run-01: ~42 such hangs).
            "stream_transport": True, "first_byte_timeout": 300, "idle_timeout": 180,
            "max_attempts": 4, "retry_backoff_seconds": 5,
            "tool_observation_mode": "certified_summary", "experiment_receipt_context": True,
        })
        cfg["llm"]["reasoner"] = {
            "model": MODEL_NAME, "temperature": spec["temperature_reasoner"], "max_tokens": 131072,
            "recovery_max_tokens": 32768, "code_gen_max_tokens": 32768, "num_ctx": 1048576, "think": "max",
        }
        cfg["llm"]["fast"] = {"model": MODEL_NAME, "temperature": 0.35, "max_tokens": 32768, "num_ctx": 1048576, "think": "max"}
        cfg["llm"]["reflection"] = {"max_tokens": 65536, "think": "max"}
        cfg["atlas"] = {"model": MODEL_NAME, "peer_review_timeout_seconds": 600}
        contract = CONTRACT.format(cell=spec["cell"], model=MODEL_NAME, title=spec["title"], max_cycles=max_cycles,
                                   finish_hint=max(1, max_cycles - 3), wall_hours=round(wall_timeout / 3600, 1),
                                   tool_manual=manual)
        cfg["heartbeat"] = {
            "cell_id": spec["cell"],
            "inject_scientific_tool_schemas": True,
            "allowed_scientific_tools": TOOLS,
            "allowed_actions": ACTIONS,
            "operating_contract": contract,
            "frontier_board_path": str(board_path),
            "sota_baselines": baselines,
            "stagnation_pivot_cycles": 4,
            "max_cycles": max_cycles,
            "base_interval_seconds": 1, "focused_interval_seconds": 1, "idle_interval_seconds": 2,
            "max_cycles_before_reflection": 5,
            "memory_checkpoint_interval": 5,
            "continuous_mission": False,
            "require_tool_certificate": False,
            "require_session_synthesis_validation": False,
            "max_consecutive_decision_failures": 8,
            "max_total_decision_failures": 24,
            "experiment_receipt_projection": "legacy",
        }
        cfg["evidence"] = {"enabled": True, "root": "./data/execution_evidence", "provenance_per_run": False,
                           "additional_sources": [str(ROOT / "core" / "sota_seeds" / "open_math_frontier.py"),
                                                  str(ROOT / "core" / "frontier_board.py")]}
        cfg["memory"].update({
            "namespace_by_mission": True, "mission_namespace": spec["slug"], "mission_memory_root": "./data/missions",
            "vector_db_path": "./data/chromadb", "knowledge_graph_path": "./data/knowledge_graph.json",
            "episodic_log_path": "./data/episodic_memory.jsonl", "max_episodic_before_consolidation": 1000,
            "belief_confidence_threshold": 0.3,
        })
        cfg["skills"] = {"library_path": "./data/skill_library", "max_retrieval": 5, "use_embedding_recall": False}
        cfg["research"] = {"max_papers_per_search": 8, "sources": ["arxiv", "semantic_scholar"], "download_pdfs": False}
        cfg["curiosity"] = {"epistemic_weight": 0.85, "surprise_threshold": 0.45, "novelty_decay": 0.95}
        cfg["communication"] = {"method": "file", "breakthrough_threshold": 0.55, "report_path": "./reports/", "max_reports_per_day": 10}
        cfg["sandbox"] = {
            "enabled": True, "use_docker": False, "require_isolation": False, "allow_network": False,
            "allow_subprocess": False, "max_execution_time": sbx_time, "max_cpu_workers": 1, "max_memory_mb": sbx_mem,
            "allowed_languages": ["python"],
        }
        cfg["logging"] = {"level": "INFO", "thought_log_path": "./logs/stream_of_consciousness.jsonl",
                          "action_log_path": "./logs/actions.jsonl"}
        cfg_bytes = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True).encode("utf-8")
        cfg_path = cell_dir / "config.yaml"
        cfg_path.write_bytes(cfg_bytes)
        manifest.append({
            "cell": spec["cell"], "slug": spec["slug"], "title": spec["title"], "discipline": spec["discipline"],
            "baseline_key": spec["baseline_key"], "baseline": OPEN_MATH_SOTA_BASELINES[spec["baseline_key"]],
            "model": MODEL_NAME, "cell_dir": str(cell_dir), "config_path": str(cfg_path),
            "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(), "max_cycles": max_cycles, "tools": TOOLS,
            "frontier_board_path": str(board_path), "witness_dir": str(witness_dir), "workspace": str(workspace),
            "seeded_from": str(seed_from) if seed_from else None,
        })
    plan = {
        "schema": SCHEMA, "created_utc": datetime.now(timezone.utc).isoformat(), "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON), "python_version": pyver, "model": MODEL_NAME, "think": "max", "num_ctx": 1048576,
        "max_tokens_reasoner": 131072, "llm_timeout_seconds": llm_timeout, "max_cycles": max_cycles,
        "sandbox_time_seconds": sbx_time, "sandbox_memory_mb": sbx_mem,
        "wall_timeout_seconds": wall_timeout, "cells": manifest,
    }
    (campaign_dir / "campaign_plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return plan


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int, stagger_s: int = 0) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    run_path = campaign_dir / "campaign_run.json"
    if run_path.exists():
        raise FileExistsError("Campaign already started in this directory")
    env = dict(os.environ)
    env.update({
        "PYTHONPATH": str(ROOT), "AMY_MAX_CONCURRENT_LLM_CALLS": "1", "PYTHONUNBUFFERED": "1",
        "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        # full publication path for verified results
        "AMY_USE_LLM_ENHANCER": "1", "AMY_USE_LLM_JUDGE": "1", "AMY_USE_EVOLUTION": "1",
        "AMY_USE_LLM_METAREVIEW": "1", "AMY_PUBLICATION_LITERATURE_AUDIT": "1",
        "AMY_ENHANCER_MODEL": MODEL_NAME, "AMY_RANKING_MODEL": MODEL_NAME, "AMY_EVOLUTION_MODEL": MODEL_NAME,
    })
    state = {"schema": SCHEMA + ".run", "started_utc": datetime.now(timezone.utc).isoformat(),
             "wall_timeout_seconds": wall_timeout_s, "grace_seconds": grace_s, "status": "running",
             "timeout_triggered": False, "cells": {}}

    def save() -> None:
        tmp = run_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, run_path)

    children = []
    for idx, info in enumerate(plan["cells"]):
        if idx and stagger_s:
            # Starting all cells at once sent ten think=max requests in the same second; in the smoke test
            # most of that burst hung server-side until the client timeout.
            await asyncio.sleep(stagger_s)
        cell_dir = Path(info["cell_dir"])
        with (cell_dir / "amy_stdout.log").open("wb") as log_file:
            proc = await asyncio.create_subprocess_exec(
                str(VENV_PYTHON), "-B", str(AMY_ENTRY), "--config", info["config_path"],
                cwd=str(cell_dir), env=env, stdout=log_file, stderr=subprocess.STDOUT)
        children.append((info["cell"], proc))
        state["cells"][info["cell"]] = {"pid": proc.pid, "exit_code": None, "stopped_by": None,
                                        "started_utc": datetime.now(timezone.utc).isoformat(), "finished_utc": None}
    save()

    async def wait_one(cell: str, proc) -> None:
        rc = await proc.wait()
        rec = state["cells"][cell]
        rec["exit_code"] = rc
        rec["stopped_by"] = rec["stopped_by"] or "self"
        rec["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save()
        print(f"[{datetime.now(timezone.utc):%H:%M:%SZ}] {cell} exited rc={rc} stopped_by={rec['stopped_by']}", flush=True)

    waiters = {cell: asyncio.create_task(wait_one(cell, proc)) for cell, proc in children}
    done, pending = await asyncio.wait(waiters.values(), timeout=wall_timeout_s)
    if pending:
        state["timeout_triggered"] = True
        for cell, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = "wall_timeout_sigterm"
                proc.send_signal(signal.SIGTERM)
        save()
        done, pending = await asyncio.wait(pending, timeout=grace_s)
        for cell, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = "wall_timeout_sigkill"
                proc.kill()
        if pending:
            await asyncio.wait(pending)
    state["finished_utc"] = datetime.now(timezone.utc).isoformat()
    state["status"] = "completed"
    save()
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign-dir", required=True, type=Path)
    ap.add_argument("--max-cycles", type=int, default=30)
    ap.add_argument("--seed-from", type=Path, default=None,
                    help="previous campaign dir whose verified witnesses are copied into each cell's workspace")
    ap.add_argument("--wall-timeout", type=int, default=21600)
    ap.add_argument("--grace-seconds", type=int, default=900)
    ap.add_argument("--sandbox-seconds", type=int, default=600)
    ap.add_argument("--sandbox-memory-mb", type=int, default=1280)
    # Measured 240-385 tokens/s: a full 131072-token answer needs at most ~9 min, so 900 s also bounds hung calls.
    ap.add_argument("--llm-timeout", type=int, default=900)
    ap.add_argument("--stagger-seconds", type=int, default=60)
    ap.add_argument("--cells", nargs="*", default=None)
    ap.add_argument("--prepare-only", action="store_true")
    args = ap.parse_args()
    if not (args.campaign_dir / "campaign_plan.json").exists():
        if args.campaign_dir.exists():
            raise SystemExit(f"{args.campaign_dir} exists without campaign_plan.json (failed prepare?): remove it first")
        plan = prepare_campaign(args.campaign_dir, max_cycles=args.max_cycles, sbx_time=args.sandbox_seconds,
                                sbx_mem=args.sandbox_memory_mb, llm_timeout=args.llm_timeout,
                                wall_timeout=args.wall_timeout, cells_filter=args.cells,
                                seed_from=args.seed_from.resolve() if args.seed_from else None)
        print(f"Prepared {len(plan['cells'])} cells in {args.campaign_dir}", flush=True)
    if args.prepare_only:
        return 0
    state = asyncio.run(run_campaign(args.campaign_dir, wall_timeout_s=args.wall_timeout, grace_s=args.grace_seconds,
                                     stagger_s=args.stagger_seconds))
    print(json.dumps({"status": state["status"], "timeout_triggered": state["timeout_triggered"],
                      "cells": {c: {k: v[k] for k in ("exit_code", "stopped_by")} for c, v in state["cells"].items()}},
                     indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
