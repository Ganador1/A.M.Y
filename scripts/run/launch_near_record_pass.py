#!/usr/bin/env python3
"""Launch 10 deep full-A.M.Y agents across the 4 near-record math problems (run-03-near-record)."""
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
from core.sota_seeds.open_math_frontier import OPEN_MATH_SOTA_BASELINES  # noqa: E402

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
AMY_ENTRY = ROOT / "amy.py"
BASE_CONFIG_PATH = ROOT / "config.yaml"
MODEL_NAME = "deepseek-v4.1-flash:1214"
SCHEMA = "amy.near_record_pass.v1"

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

TOOLS = [
    "sat_solve",
    "cpsat_solve",
    "milp_solve",
    "graph_analyze",
    "smt_solve",
    "frontier_verify",
    "solver_job_start",
    "solver_job_status",
    "solver_job_cancel",
    "lean4_prove_certificate",
    "sympy_solve_equation",
    "sympy_simplify",
    "sympy_prime_analysis",
    "number_theory_advanced",
    "sequence_analyzer",
    "symbolic_calculus",
    "z3_prover",
    "z3_verify_theorem",
    "graph_theory",
    "julia_computation",
]

GROUPS: dict[str, dict] = {
    "vdw27": {
        "source_cell": "open-09-vdw27",
        "baseline_key": "W(2,7)",
        "title": "Van der Waerden W(2,7) >= 3705",
        "discipline": "Ramsey theory on the integers",
        "schema_str": '{"candidate_type": "vdw_w27_coloring", "colors": [colour of 1, ..., colour of N] with colours 0/1}',
    },
    "r310": {
        "source_cell": "open-03-r3-10",
        "baseline_key": "R(3,10)",
        "title": "Ramsey number R(3,10) = 41 (40-vertex graph)",
        "discipline": "Ramsey theory",
        "schema_str": '{"candidate_type": "ramsey_r3_10_graph", "n": 40, "edges": [[u, v], ...]} (or "adjacency")',
    },
    "r55": {
        "source_cell": "open-04-r55",
        "baseline_key": "R(5,5)",
        "title": "Ramsey number R(5,5) >= 44 (42->43 vertices)",
        "discipline": "Ramsey theory",
        "schema_str": '{"candidate_type": "ramsey_r55_graph", "n": 43, "edges": [[u, v], ...]} (or "adjacency")',
    },
    "r3333": {
        "source_cell": "open-05-r3333",
        "baseline_key": "R(3,3,3,3)",
        "title": "Multicolour Ramsey R(3,3,3,3) >= 52 (K_50 -> K_51)",
        "discipline": "Ramsey theory",
        "schema_str": '{"candidate_type": "ramsey_r3333_coloring", "coloring": n x n symmetric matrix of colours 0..3}',
    },
}

CELLS: list[dict] = [
    # Group 1: W(2,7) (3 agents)
    {
        "cell": "vdw27-01-defect-sat",
        "group": "vdw27",
        "slug": "vdw27-defect-sat",
        "role": "Multi-Defect & Boundary-Broken SAT/CP-SAT Around Verified Z_617 Witness ([1, 3703])",
        "temperature": 0.45,
        "goal_focus": (
            "Find a 2-colouring of {1,...,3704} (or longer) with no monochromatic 7-term arithmetic progression, "
            "proving W(2,7) >= 3705. SPECIALIST TRACK: Break exact 617-periodicity systematically around the "
            "verified [1, 3703] witness in your workspace/run02_seed/: "
            "(a) allow d = 3..24 defects across the 6 periods of Z_617 using CaDiCaL/Kissat/CP-SAT on [1, 3704] and [1, 3705]; "
            "(b) unlock symmetric/asymmetric boundary windows [1..W] and [3705-W..3704] (W = 40..300) while freezing the interior; "
            "(c) test almost-periodic lifts of Z_617 with shifted/repaired seams via solver_job_start for heavy SAT runs."
        ),
        "subgoals": [
            "Inspect run02_seed witnesses/dead_ends and validate your exact 7-AP checker against frontier_verify on a small prefix.",
            "Run boundary-unlocked SAT/CP-SAT (W=40..300) around W_2_7___v3704__e16df5e1ad56.json targeting [1, 3704].",
            "Run multi-defect (d=3..24 across periods) SAT/solver_job_start on almost-periodic lifts of Z_617.",
            "Submit any verified >= 3705 coloring via frontier_candidate.json and record exhausted defect regimes as dead ends.",
        ],
    },
    {
        "cell": "vdw27-02-coset-primes",
        "group": "vdw27",
        "slug": "vdw27-coset-primes",
        "role": "Multiplicative Subgroup & Cyclotomic-Coset SAT on New Moduli m >= 618",
        "temperature": 0.45,
        "goal_focus": (
            "Find a 2-colouring of {1,...,3704} (or longer) avoiding monochromatic 7-APs, proving W(2,7) >= 3705. "
            "SPECIALIST TRACK: Any 7-AP-free cyclic 2-colouring of Z_m for m >= 618 immediately yields a valid colouring "
            "of length 6*m >= 3708 (or 6*m+1 >= 3709)! Systematically sweep primes p in [619, 853] and composites m >= 618: "
            "factor p-1, build compact orbit-quotient CNFs over multiplicative subgroups H <= F_p^* of order 2..40 "
            "(15..120 boolean variables) plus palindromic/anti-palindromic cyclic encodings, and solve with cadical195/kissat404 "
            "or solver_job_start. Do NOT repeat unguided plain local search on Z_619."
        ),
        "subgoals": [
            "Review run02_seed and build exact cyclic Z_m 7-AP quotient CNF builder for multiplicative cosets.",
            "Sweep primes p in [619, 761] across subgroup orders d | (p-1) with compact SAT (cadical195/kissat404).",
            "Test palindromic, skew-symmetric, and 2-block cyclic lifts on promising moduli m >= 618 via solver_job_start.",
            "Expand any 7-AP-free Z_m hit to [1, 6*m] or [1, 6*m+1], verify via frontier_verify, and submit frontier_candidate.json.",
        ],
    },
    {
        "cell": "vdw27-03-tabu-jobs",
        "group": "vdw27",
        "slug": "vdw27-tabu-jobs",
        "role": "Long-Horizon Background Search (solver_job_start 2-4h + Julia JIT WalkSAT/ProbSAT/Tabu)",
        "temperature": 0.55,
        "goal_focus": (
            "Find a 2-colouring of {1,...,3704} (or longer) avoiding monochromatic 7-APs, proving W(2,7) >= 3705. "
            "SPECIALIST TRACK: Deploy high-throughput long-horizon background search via solver_job_start (wall_seconds 7200..14400) "
            "and/or compiled Julia JIT (julia_computation) minimizing monochromatic 7-AP violations on [1, 3704..3720], "
            "warm-started from W_2_7___v3704__e16df5e1ad56.json and sibling witnesses on shared_frontiers/vdw27. "
            "Use incremental per-position AP-conflict counts, ProbSAT/WalkSAT with clause weights, and block-repair LNS."
        ),
        "subgoals": [
            "Benchmark fast incremental 7-AP delta evaluator in Python/Julia on the seeded 3703 witness.",
            "Launch a 2-4h solver_job_start ProbSAT/WalkSAT/Tabu worker targeting zero violations on N=3704..3712.",
            "Cross-check checkpoints from the background job and seed multi-neighborhood block-repair LNS.",
            "Submit any 0-violation [1, >=3704] witness immediately to frontier_candidate.json on the shared board.",
        ],
    },
    # Group 2: R(3,10) (3 agents)
    {
        "cell": "r310-01-nonabelian-quotients",
        "group": "r310",
        "slug": "r310-nonabelian-quotients",
        "role": "Non-Abelian Cayley Graphs of Order 40 & Small-Orbit Quotient SAT (n=40)",
        "temperature": 0.45,
        "goal_focus": (
            "Find a triangle-free graph on 40 vertices with independence number <= 9, proving R(3,10) = 41. "
            "SPECIALIST TRACK: Inherited dead ends already proved UNSAT on cyclic/abelian Cayley graphs of order 39-42 — "
            "DO NOT REPEAT THEM. Instead systematically enumerate and SAT-encode: "
            "(a) ALL non-abelian groups of order 40 (D_20, Q_40, Z_5 x| Z_8, Z_2 x D_10, Z_2 x (Z_5 x| Z_4), F_20 x Z_2, etc.) "
            "for inverse-closed sum-free Cayley connection sets with alpha <= 9; "
            "(b) 2-orbit (Z_20, D_10), 4-orbit (Z_10, D_5), 5-orbit (Z_8, Q_8, D_4), and 8-orbit (Z_5) quotient SAT/CEGAR "
            "models on n=40 with lazy independent-10-set cuts via cadical195/kissat404 or solver_job_start."
        ),
        "subgoals": [
            "Audit shared_frontiers/r310 dead ends and construct exact non-abelian group tables of order 40.",
            "Run exhaustive SAT/CEGAR over all non-abelian order-40 Cayley graphs (skipping already-refuted abelian groups).",
            "Solve 2-orbit (Z_20/D_10), 4-orbit (Z_10/D_5), and 5-orbit (Z_8/D_4) n=40 quotient SAT models with lazy I_10 cuts.",
            "Submit any verified 40-vertex graph via frontier_candidate.json and record genuinely exhausted quotients as dead ends.",
        ],
    },
    {
        "cell": "r310-02-r39-neighborhood",
        "group": "r310",
        "slug": "r310-r39-neighborhood",
        "role": "Neighborhood Decomposition 1 + d + (39-d) Over (3,9)-Graphs & Multi-Vertex Ruin-and-Recreate (k=2..6)",
        "temperature": 0.45,
        "goal_focus": (
            "Find a triangle-free graph on 40 vertices with independence number <= 9, proving R(3,10) = 41. "
            "SPECIALIST TRACK: Use the classic 1 + d + (39-d) neighborhood decomposition around a vertex v of degree d in {7, 8, 9}: "
            "N(v) = I_d is independent, and non-neighborhood H is triangle-free on 39-d in {30, 31, 32} vertices with alpha(H) <= 9 "
            "(an R(3,9)-graph!). Build diverse verified 30/31/32-vertex (3,9)-graphs (and k=2..6 vertex deletions of the verified "
            "39-vertex G_39 in run02_seed — skipping refuted k=1!) and solve the bipartite attachment to I_d using exact SAT/CP-SAT + lazy I_10 cuts."
        ),
        "subgoals": [
            "Load R_3_10___v40__6bc3d86df4ac.json (G_39) and validate exact triangle-free + alpha<=9 checker.",
            "Generate diverse 30/31/32-vertex (3,9)-graphs H (d=7,8,9) and k=2..6 vertex-deleted cores of G_39.",
            "Encode exact triangle-free bipartite attachment + lazy independent-10-set CEGAR cuts via SAT/CP-SAT & solver_job_start.",
            "Submit any verified 40-vertex witness to frontier_candidate.json and record UNSAT decompositions as dead ends.",
        ],
    },
    {
        "cell": "r310-03-tabu-jobs",
        "group": "r310",
        "slug": "r310-tabu-jobs",
        "role": "Long-Horizon Bitset Tabu / Simulated Annealing / Julia JIT Search on n=40",
        "temperature": 0.55,
        "goal_focus": (
            "Find a triangle-free graph on 40 vertices with independence number <= 9, proving R(3,10) = 41. "
            "SPECIALIST TRACK: Launch long-horizon solver_job_start (7200..14400s) and Julia JIT (julia_computation) bitset "
            "search jobs on n=40 minimizing w3 * #K_3 + w10 * #I_10 (or maintaining strict triangle-freeness via valid edge swaps "
            "while driving #I_10 -> 0 with incremental bitset independent-set sampling + exact verification), warm-started from G_39 + 1 "
            "and near-regular degree 7..8 triangle-free graphs."
        ),
        "subgoals": [
            "Build fast bitset #K_3 / #I_10 incremental evaluator in Julia JIT / Python benchmarked on G_39.",
            "Launch 2-4h solver_job_start tabu/SA worker on n=40 (degree 7..9 triangle-free or soft-K3 manifold).",
            "Inspect checkpoints, run exact verification via graph_analyze/frontier_verify on low-defect graphs.",
            "Publish any 0-defect 40-vertex (3,10)-graph to frontier_candidate.json on the shared board.",
        ],
    },
    # Group 3: R(5,5) (2 agents)
    {
        "cell": "r55-01-quotient-sat",
        "group": "r55",
        "slug": "r55-quotient-sat",
        "role": "Non-Refuted Quotient SAT (Z_7, Z_6, Z_3, D_3, Z_2) & Exoo-42 Reconstruction -> n=43",
        "temperature": 0.45,
        "goal_focus": (
            "Advance R(5,5) toward >= 44 (43-vertex (5,5)-free graph). Current shared witness is 41 vertices (R(5,5) >= 42). "
            "Respect all 6 inherited dead ends (C_21, C_43, C_14, delete-1-add-2 of n=41). "
            "First reconstruct a verified 42-vertex (5,5)-free graph (R(5,5) >= 43, SOTA match) via Z_7 (6 orbits), Z_6 (7 orbits), "
            "Z_2 (21 pairs), or Paley-41 multi-vertex repair (k=2..6), publish it immediately to the shared board so your sibling "
            "can warm-start, and then attack n=43 via non-refuted quotients (Z_7 6+1, Z_6 7+1, Z_3 14+1, Z_2 21+1) or SAT+CEGAR."
        ),
        "subgoals": [
            "Audit run02_seed witnesses/dead ends and validate exact K_5/I_5 bitset verifier.",
            "Reconstruct a verified 42-vertex (5,5)-free witness (R(5,5)>=43) via Z_7/Z_6/Z_2 quotient SAT or Paley-41 repair and submit it.",
            "Attack n=43 (R(5,5)>=44) using non-refuted quotient SAT + lazy K_5/I_5 CEGAR cuts via cadical195/solver_job_start.",
            "Publish any 42- or 43-vertex witness to frontier_candidate.json and record exhausted quotient families.",
        ],
    },
    {
        "cell": "r55-02-tabu-jobs",
        "group": "r55",
        "slug": "r55-tabu-jobs",
        "role": "Long-Horizon Bitset Incremental (K_5, I_5) Tabu / SA / Julia JIT on n=42 -> 43",
        "temperature": 0.55,
        "goal_focus": (
            "Advance R(5,5) toward >= 44 (43-vertex (5,5)-free graph). Current shared witness is 41 vertices (value 42). "
            "SPECIALIST TRACK: Implement ultra-fast bitset incremental #K_5 + #I_5 delta evaluation (recomputing only common-neighbor "
            "triangles of flipped edge (u,v), O(n) per move!) in solver_job_start (7200..14400s) and Julia JIT (julia_computation) "
            "to drive E = #K_5 + #I_5 -> 0 on n=42 (SOTA 43) and n=43 (record 44), warm-started from R_5_5___v42__fe8ee8d77433.json "
            "and from any n=42 witness published by r55-01-quotient-sat on shared_frontiers/r55."
        ),
        "subgoals": [
            "Benchmark O(n)-delta bitset K_5+I_5 evaluator in Julia JIT / Python on the seeded n=41 witness.",
            "Launch 2-4h solver_job_start incremental tabu/SA worker targeting n=42 (value 43) first, then n=43 (value 44).",
            "Monitor shared_frontiers/r55/witnesses/ for sibling n=42 witnesses to warm-start n=43 tabu search.",
            "Submit every verified improvement (n=42, then n=43) immediately to frontier_candidate.json.",
        ],
    },
    # Group 4: R(3,3,3,3) (2 agents)
    {
        "cell": "r3333-01-chung-color-sym",
        "group": "r3333",
        "slug": "r3333-chung-color-sym",
        "role": "Chung K_50 (3x16+2) Reconstruction & Color-Permuting Automorphism SAT on K_51",
        "temperature": 0.45,
        "goal_focus": (
            "Advance R(3,3,3,3) toward >= 52 (4-colouring of K_51 with no monochromatic triangle). Current shared witness is K_49 (value 50). "
            "Respect all 5 inherited dead ends (Z_50, GF(49)+1, Z_17/D_17/Z_25/D_25 fixed-color orbits, 2-vertex ext of K_49). "
            "First reconstruct Chung's (1973) verified 4-colouring of K_50 (3 copies of Clebsch/Greenwood-Gleason K_16 + 2 vertices -> R(3,3,3,3) >= 51) "
            "and publish it to the shared board immediately! Then encode COLOR-PERMUTING symmetry quotients on K_51 (where a vertex automorphism "
            "simultaneously permutes the 4 colours — e.g. 3-cycle or 4-cycle on colours, NOT fixed-colour orbits!) via cadical195/cpsat_solve/solver_job_start."
        ),
        "subgoals": [
            "Audit shared_frontiers/r3333 dead ends and reconstruct Greenwood-Gleason K_16 3-coloring + Chung K_50 witness.",
            "Verify and submit K_50 (R(3,3,3,3) >= 51, SOTA match) to frontier_candidate.json for sibling warm-start.",
            "Formulate color-permuting symmetry quotient SAT/CP-SAT on K_51 (order 3, 4, 5, 10, 17 color-mixing automorphisms).",
            "Solve K_51 quotients/ruin-and-recreate around K_50, submit any K_51 hit, and record exhausted color-permuting families.",
        ],
    },
    {
        "cell": "r3333-02-tabu-jobs",
        "group": "r3333",
        "slug": "r3333-tabu-jobs",
        "role": "Long-Horizon 4-Color Bitset Triangle-Minimizing Tabu / WalkSAT / Julia JIT on K_50 -> K_51",
        "temperature": 0.55,
        "goal_focus": (
            "Advance R(3,3,3,3) toward >= 52 (4-colouring of K_51 with no monochromatic triangle). Current shared witness is K_49 (value 50). "
            "SPECIALIST TRACK: Build an ultra-fast bitset incremental monochromatic-triangle counter "
            "(delta = popcount(adj[c_new][u] & adj[c_new][v]) - popcount(adj[c_old][u] & adj[c_old][v]), O(1) per move!) "
            "in solver_job_start (7200..14400s) and Julia JIT (julia_computation) to solve K_50 (SOTA 51) and attack K_51 (record 52), "
            "warm-started from K_49 and from Chung's K_50 once published on shared_frontiers/r3333."
        ),
        "subgoals": [
            "Benchmark O(1) uint64-bitset monochromatic triangle delta search in Julia JIT / Python on K_49 -> K_50.",
            "Launch 2-4h solver_job_start 4-color tabu/WalkSAT worker targeting K_50 (value 51) then K_51 (value 52).",
            "Check shared_frontiers/r3333/witnesses/ for sibling K_50 witnesses to warm-start K_51 ruin-and-recreate.",
            "Submit every verified K_50 or K_51 witness immediately to frontier_candidate.json.",
        ],
    },
]

TOOL_MANUAL = """## TOOL MANUAL (verified toolchain for run-03-near-record)
W. YOUR PERSISTENT WORKSPACE: {workspace} (survives all cycles; read/write files here with absolute paths).
   {seed_note}
S. SHARED SIBLING FRONTIER BOARD ({shared_board_path}):
   You share your Frontier Board and witness directory ({witness_dir}) with your teammate(s) working on the exact same problem!
   Whenever ANY teammate verifies a new witness or refutes a strategy family, it appears on `Shared Verified Frontier Board` and in {witness_dir}.
   NEVER repeat a `dead_ends` family already on the board, and inspect {witness_dir} periodically for new sibling witnesses you can warm-start from!
A. `experiment` = Python {pyver} sandbox (`sandbox.max_execution_time = {sbx_time} s`, 1 CPU, {sbx_mem} MB RSS, no network, no `subprocess` / `importlib` / `exec(` / `eval(` / `ctypes`).
   Installed: ortools 9.15 (`cp_model`, use `num_workers = 1`), python-sat (`cadical153`, `cadical195`, `glucose4`, `kissat404`, `maplechrono`), z3, networkx 3.6, numpy 2.5, scipy 1.18 (HiGHS), highspy, sympy 1.14, mpmath.
   Keep stdout < 4,000 bytes (write large JSON/CNF files into `{workspace}`). Stop cleanly before {sbx_time} s so exit code is 0.
B. Submitting a witness: write `frontier_candidate.json` in your working directory (<= 8 MB) with schema `{schema_str}`.
   Host verifier re-checks from scratch and updates the shared Frontier Board & `{witness_dir}`.
   Record exhausted families in `frontier_dead_end.json` (`{{"family": "...", "reason": "..."}}`).
C. `run_scientific_tool` (domain `"mathematics"`):
   - `julia_computation`: plain Julia 1.x JIT code (e.g., ultra-fast bitset/array tabu search; ~1 s startup).
   - `solver_job_start`: JSON object `{{"workspace": "{workspace}", "code": "<python>" | "script_path": "<workspace>/s.py", "wall_seconds": 14400, "max_memory_mb": 1536, "name": "label"}}` -> background process (up to 4h, keeps running while you think! Always pass a valid JSON object string). Use `solver_job_start` for long CaDiCaL/Kissat/CP-SAT/tabu runs!
   - `solver_job_status`: `{{"workspace": "{workspace}"[, "job_id": "..."]}}`; `solver_job_cancel`: `{{"workspace": "{workspace}", "job_id": "..."}}`.
   - `sat_solve` (hard foreground limit 240s; for longer runs use `solver_job_start`), `cpsat_solve`, `milp_solve`, `graph_analyze`, `smt_solve`, `frontier_verify`, `lean4_prove_certificate`, `sympy_*`, `z3_prover`, `z3_verify_theorem`, `graph_theory`, `number_theory_advanced`.
E. Literature: `research` (arXiv/Semantic Scholar preprints) & `search_literature` (OpenAlex/Crossref). Treat any advance over baseline as a CANDIDATE requiring host verification."""

CONTRACT = """A.M.Y NEAR-RECORD SPECIALIST CAMPAIGN CONTRACT ({cell} | Team: {group} | Role: {role})
1. TEAM GOAL: Beat the published frontier for {title} ({baseline_key}). NEVER repeat `dead_ends` on the shared Frontier Board.
2. HONESTY: Ground every claim in real `experiment` / `run_scientific_tool` IDs and host verdicts.
3. METHOD & SPEED: Use Julia JIT (`julia_computation`) and long background `solver_job_start` workers (2-4h) instead of single-threaded Python loops, and use exact SAT/CP-SAT quotients with `cadical195`/`kissat404` on non-refuted symmetries. Keep foreground `sat_solve` <= 240s (otherwise use `solver_job_start`).
4. BUDGET: {max_cycles} cycles, {wall_hours}h campaign wall clock. Call `finish_session` around cycle {finish_hint} with real IDs, best verified value, dead ends, and next steps.
5. PUBLICATION: Use `write_paper` only after the host verifies a strict SOTA advance (`NEW_SOTA_ADVANCE`).
{tool_manual}"""


def _seed_shared_group(group_key: str, ginfo: dict, seed_from: Path | None, shared_root: Path) -> dict:
    gdir = shared_root / group_key
    wdir = gdir / "witnesses"
    wdir.mkdir(parents=True, exist_ok=True)
    bpath = gdir / "frontier_board.json"
    bkey = ginfo["baseline_key"]
    baselines = {bkey: OPEN_MATH_SOTA_BASELINES[bkey]}
    board = FrontierBoard(bpath, sota_baselines=baselines)

    copied_witnesses = 0
    copied_dead_ends = 0
    if seed_from is not None:
        src_cell_dir = seed_from / ginfo["source_cell"]
        src_wdir = src_cell_dir / "frontier" / "witnesses"
        if src_wdir.is_dir():
            for wf in sorted(src_wdir.glob("*.json")):
                (wdir / wf.name).write_bytes(wf.read_bytes())
                copied_witnesses += 1
        src_bpath = src_cell_dir / "frontier" / "frontier_board.json"
        if src_bpath.is_file():
            src_board = json.loads(src_bpath.read_text(encoding="utf-8"))
            for rv in (src_board.get("verified_records") or {}).values():
                notes = str(rv.get("notes") or "")
                if "witness=" in notes:
                    wname = Path(notes.split("witness=", 1)[1].strip()).name
                    if (wdir / wname).is_file():
                        notes = f"witness={wdir / wname}"
                board.record_verified_result(
                    target=str(rv["target"]),
                    value=rv["value"],
                    kind=str(rv.get("kind", "lower_bound")),
                    cell=str(rv.get("cell", ginfo["source_cell"])),
                    experiment_id=str(rv.get("experiment_id", "")),
                    verifier=str(rv.get("verifier", "run02_host_verified")),
                    verified_independently=True,
                    witness_sha256=str(rv.get("witness_sha256", "")),
                    lean_experiment_id=str(rv.get("lean_experiment_id", "")),
                    rate=rv.get("rate"),
                    notes=notes,
                )
            for de in src_board.get("dead_ends") or []:
                if board.record_dead_end(
                    family=str(de.get("family", "")),
                    reason=str(de.get("reason", "")),
                    cell=str(de.get("cell", ginfo["source_cell"])),
                    experiment_id=str(de.get("experiment_id", "")),
                ):
                    copied_dead_ends += 1

    return {
        "group": group_key,
        "board_path": str(bpath),
        "witness_dir": str(wdir),
        "baselines": baselines,
        "copied_witnesses": copied_witnesses,
        "copied_dead_ends": copied_dead_ends,
        "snapshot": board.snapshot(),
    }


def _seed_cell_workspace(seed_from: Path | None, source_cell: str, workspace: Path, shared_group: dict) -> str:
    seed_dir = workspace / "run02_seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    copied_ws = 0
    if seed_from is not None:
        src_cell_dir = seed_from / source_cell
        src_wdir = src_cell_dir / "frontier" / "witnesses"
        if src_wdir.is_dir():
            for wf in sorted(src_wdir.glob("*.json")):
                (seed_dir / wf.name).write_bytes(wf.read_bytes())
        src_ws = src_cell_dir / "workspace"
        if src_ws.is_dir():
            for p in sorted(src_ws.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(src_ws)
                if rel.parts[0] in ("jobs", "__pycache__", "previous_run_witnesses"):
                    continue
                if "__pycache__" in rel.parts:
                    continue
                if p.suffix.lower() not in (".json", ".py"):
                    continue
                if p.stat().st_size > 2 * 1024 * 1024:
                    continue
                dst = seed_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(p.read_bytes())
                copied_ws += 1

    snap = shared_group["snapshot"]
    des = snap.get("dead_ends") or []
    if des:
        (seed_dir / "previous_dead_ends.json").write_text(json.dumps(des, indent=2), encoding="utf-8")
    recs = snap.get("verified_records") or {}
    best = "; ".join(f"{r['target']}={r['value']} ({r.get('sota_status')})" for r in recs.values())
    return (
        f"Seeded from {source_cell} ({shared_group['copied_witnesses']} verified witnesses, {copied_ws} workspace files, "
        f"{len(des)} dead ends in {seed_dir}). Shared board best: {best or 'none'}."
    )


def _seed_cell_state(cell_dir: Path, slug: str, subgoals: list[str]) -> None:
    mission = cell_dir / "data" / "missions" / slug
    mission.mkdir(parents=True, exist_ok=True)
    for sub in ("data/experiments", "data/execution_evidence", "data/skill_library", "logs", "reports", "papers", "sandbox/scripts"):
        (cell_dir / sub).mkdir(parents=True, exist_ok=True)
    now = time.time()
    goals = [
        {
            "id": uuid.uuid4().hex[:8],
            "description": text,
            "parent_id": None,
            "status": "active",
            "priority": round(max(0.55, 0.95 - 0.05 * i), 2),
            "created_at": now,
            "completed_at": None,
            "retired_at": None,
            "retirement_reason": "",
            "depth": 1,
            "result": "",
            "attempts": 0,
            "max_attempts": 10,
        }
        for i, text in enumerate(subgoals)
    ]
    (mission / "goal_stack.json").write_text(
        json.dumps({"mission_id": None, "mission_goal": "", "subgoals": goals}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def prepare_campaign(
    campaign_dir: Path,
    *,
    max_cycles: int,
    sbx_time: int,
    sbx_mem: int,
    llm_timeout: int,
    wall_timeout: int,
    seed_from: Path | None,
    cells_filter: list[str] | None,
) -> dict:
    campaign_dir = campaign_dir.resolve()
    for required in (VENV_PYTHON, AMY_ENTRY, ROOT / "core" / "frontier_board.py", ROOT / "core" / "sota_seeds" / "open_math_frontier.py"):
        if not required.exists():
            raise FileNotFoundError(f"Required runtime file missing: {required}")
    campaign_dir.mkdir(parents=True, exist_ok=False)

    base_cfg = yaml.safe_load(BASE_CONFIG_PATH.read_text(encoding="utf-8"))
    pyver = subprocess.run(
        [str(VENV_PYTHON), "-c", "import sys;print(sys.version.split()[0])"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    shared_root = campaign_dir / "shared_frontiers"
    shared_groups = {
        gk: _seed_shared_group(gk, ginfo, seed_from, shared_root)
        for gk, ginfo in GROUPS.items()
    }

    selected = [c for c in CELLS if not cells_filter or c["cell"] in cells_filter]
    if not selected:
        raise ValueError("No cells selected")

    manifest_cells = []
    for spec in selected:
        gk = spec["group"]
        ginfo = GROUPS[gk]
        sgroup = shared_groups[gk]
        cell_dir = campaign_dir / spec["cell"]
        cell_dir.mkdir(parents=True, exist_ok=False)
        _seed_cell_state(cell_dir, spec["slug"], spec["subgoals"])

        workspace = cell_dir / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        seed_note = _seed_cell_workspace(seed_from, ginfo["source_cell"], workspace, sgroup)

        base = OPEN_MATH_SOTA_BASELINES[ginfo["baseline_key"]]
        bound = f"best published: {ginfo['baseline_key']} >= {base['lower']}" + (
            f", upper bound {base['upper']}" if "upper" in base else ""
        )
        goal = (
            f"{spec['goal_focus']} Current status ({bound}; source: {base['source']}; checked {base['checked_utc']}). "
            f"Submit verified witnesses as frontier_candidate.json with schema {ginfo['schema_str']}."
        )
        manual = TOOL_MANUAL.format(
            pyver=pyver,
            sbx_time=sbx_time,
            sbx_mem=sbx_mem,
            witness_dir=sgroup["witness_dir"],
            shared_board_path=sgroup["board_path"],
            workspace=workspace,
            seed_note=seed_note,
            schema_str=ginfo["schema_str"],
        )
        contract = CONTRACT.format(
            cell=spec["cell"],
            group=gk,
            role=spec["role"],
            title=ginfo["title"],
            baseline_key=ginfo["baseline_key"],
            max_cycles=max_cycles,
            finish_hint=max(1, max_cycles - 4),
            wall_hours=round(wall_timeout / 3600, 1),
            tool_manual=manual,
        )

        cfg = copy.deepcopy(base_cfg)
        cfg["mission"] = {
            "goal": goal,
            "description": f"{ginfo['title']} — {spec['role']}",
            "urgency": "high",
        }
        cfg["llm"].update(
            {
                "provider": "ollama_cloud",
                "base_url": "https://ollama.com/api",
                "max_concurrency": 1,
                "total_timeout": llm_timeout,
                "read_timeout": llm_timeout,
                "stream_transport": True,
                "first_byte_timeout": 300,
                "idle_timeout": 180,
                "max_attempts": 4,
                "retry_backoff_seconds": 5,
                "tool_observation_mode": "certified_summary",
                "experiment_receipt_context": True,
            }
        )
        cfg["llm"]["reasoner"] = {
            "model": MODEL_NAME,
            "temperature": spec["temperature"],
            "max_tokens": 131072,
            "recovery_max_tokens": 32768,
            "code_gen_max_tokens": 32768,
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
            "peer_review_timeout_seconds": 600,
        }
        cfg["heartbeat"] = {
            "cell_id": spec["cell"],
            "inject_scientific_tool_schemas": True,
            "allowed_scientific_tools": TOOLS,
            "allowed_actions": ACTIONS,
            "operating_contract": contract,
            "frontier_board_path": sgroup["board_path"],
            "sota_baselines": sgroup["baselines"],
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
            "max_consecutive_decision_failures": 10,
            "max_total_decision_failures": 30,
            "experiment_receipt_projection": "legacy",
        }
        cfg["evidence"] = {
            "enabled": True,
            "root": "./data/execution_evidence",
            "provenance_per_run": False,
            "additional_sources": [
                str(ROOT / "core" / "sota_seeds" / "open_math_frontier.py"),
                str(ROOT / "core" / "frontier_board.py"),
            ],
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
        cfg["skills"] = {"library_path": "./data/skill_library", "max_retrieval": 5, "use_embedding_recall": False}
        cfg["research"] = {"max_papers_per_search": 8, "sources": ["arxiv", "semantic_scholar"], "download_pdfs": False}
        cfg["curiosity"] = {"epistemic_weight": 0.85, "surprise_threshold": 0.45, "novelty_decay": 0.95}
        cfg["communication"] = {"method": "file", "breakthrough_threshold": 0.55, "report_path": "./reports/", "max_reports_per_day": 10}
        cfg["sandbox"] = {
            "enabled": True,
            "use_docker": False,
            "require_isolation": False,
            "allow_network": False,
            "allow_subprocess": False,
            "max_execution_time": sbx_time,
            "max_cpu_workers": 1,
            "max_memory_mb": sbx_mem,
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
                "group": gk,
                "slug": spec["slug"],
                "title": f"{ginfo['title']} ({spec['role']})",
                "discipline": ginfo["discipline"],
                "baseline_key": ginfo["baseline_key"],
                "baseline": base,
                "model": MODEL_NAME,
                "cell_dir": str(cell_dir),
                "config_path": str(cfg_path),
                "config_sha256": hashlib.sha256(cfg_bytes).hexdigest(),
                "max_cycles": max_cycles,
                "tools": TOOLS,
                "frontier_board_path": sgroup["board_path"],
                "witness_dir": sgroup["witness_dir"],
                "workspace": str(workspace),
                "seeded_from": str(seed_from) if seed_from else None,
            }
        )

    plan = {
        "schema": SCHEMA,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint": str(AMY_ENTRY),
        "python": str(VENV_PYTHON),
        "python_version": pyver,
        "model": MODEL_NAME,
        "think": "max",
        "num_ctx": 1048576,
        "max_tokens_reasoner": 131072,
        "llm_timeout_seconds": llm_timeout,
        "max_cycles": max_cycles,
        "sandbox_time_seconds": sbx_time,
        "sandbox_memory_mb": sbx_mem,
        "wall_timeout_seconds": wall_timeout,
        "shared_groups": {
            gk: {
                "board_path": sg["board_path"],
                "witness_dir": sg["witness_dir"],
                "copied_witnesses": sg["copied_witnesses"],
                "copied_dead_ends": sg["copied_dead_ends"],
            }
            for gk, sg in shared_groups.items()
        },
        "cells": manifest_cells,
    }
    (campaign_dir / "campaign_plan.json").write_text(
        json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return plan


async def run_campaign(campaign_dir: Path, *, wall_timeout_s: int, grace_s: int, stagger_s: int) -> dict:
    campaign_dir = campaign_dir.resolve()
    plan = json.loads((campaign_dir / "campaign_plan.json").read_text(encoding="utf-8"))
    run_path = campaign_dir / "campaign_run.json"
    if run_path.exists():
        raise FileExistsError("Campaign already started in this directory")

    env = dict(os.environ)
    env.update(
        {
            "PYTHONPATH": str(ROOT),
            "AMY_MAX_CONCURRENT_LLM_CALLS": "1",
            "PYTHONUNBUFFERED": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "AMY_USE_LLM_ENHANCER": "1",
            "AMY_USE_LLM_JUDGE": "1",
            "AMY_USE_EVOLUTION": "1",
            "AMY_USE_LLM_METAREVIEW": "1",
            "AMY_PUBLICATION_LITERATURE_AUDIT": "1",
            "AMY_ENHANCER_MODEL": MODEL_NAME,
            "AMY_RANKING_MODEL": MODEL_NAME,
            "AMY_EVOLUTION_MODEL": MODEL_NAME,
        }
    )

    state = {
        "schema": SCHEMA + ".run",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "wall_timeout_seconds": wall_timeout_s,
        "grace_seconds": grace_s,
        "stagger_seconds": stagger_s,
        "status": "running",
        "timeout_triggered": False,
        "cells": {},
    }

    def save() -> None:
        tmp = run_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, run_path)

    children = []
    for idx, info in enumerate(plan["cells"]):
        if idx and stagger_s:
            await asyncio.sleep(stagger_s)
        cell_dir = Path(info["cell_dir"])
        with (cell_dir / "amy_stdout.log").open("wb") as log_file:
            proc = await asyncio.create_subprocess_exec(
                str(VENV_PYTHON),
                "-B",
                str(AMY_ENTRY),
                "--config",
                info["config_path"],
                cwd=str(cell_dir),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
        children.append((info["cell"], proc))
        state["cells"][info["cell"]] = {
            "pid": proc.pid,
            "group": info["group"],
            "exit_code": None,
            "stopped_by": None,
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "finished_utc": None,
        }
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
    _, pending = await asyncio.wait(waiters.values(), timeout=wall_timeout_s)
    if pending:
        state["timeout_triggered"] = True
        for cell, proc in children:
            if proc.returncode is None:
                state["cells"][cell]["stopped_by"] = "wall_timeout_sigterm"
                proc.send_signal(signal.SIGTERM)
        save()
        _, pending = await asyncio.wait(pending, timeout=grace_s)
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
    ap.add_argument("--seed-from", type=Path, default=None)
    ap.add_argument("--max-cycles", type=int, default=55)
    ap.add_argument("--sandbox-seconds", type=int, default=900)
    ap.add_argument("--sandbox-memory-mb", type=int, default=1280)
    ap.add_argument("--llm-timeout", type=int, default=900)
    ap.add_argument("--wall-timeout", type=int, default=36000)
    ap.add_argument("--grace-seconds", type=int, default=960)
    ap.add_argument("--stagger-seconds", type=int, default=25)
    ap.add_argument("--cells", nargs="*", default=None)
    ap.add_argument("--prepare-only", action="store_true")
    args = ap.parse_args()

    if not (args.campaign_dir / "campaign_plan.json").exists():
        if args.campaign_dir.exists():
            raise SystemExit(f"{args.campaign_dir} exists without campaign_plan.json: remove it first")
        plan = prepare_campaign(
            args.campaign_dir,
            max_cycles=args.max_cycles,
            sbx_time=args.sandbox_seconds,
            sbx_mem=args.sandbox_memory_mb,
            llm_timeout=args.llm_timeout,
            wall_timeout=args.wall_timeout,
            seed_from=args.seed_from.resolve() if args.seed_from else None,
            cells_filter=args.cells,
        )
        print(f"Prepared {len(plan['cells'])} cells in {args.campaign_dir}", flush=True)
    if args.prepare_only:
        return 0

    state = asyncio.run(
        run_campaign(
            args.campaign_dir,
            wall_timeout_s=args.wall_timeout,
            grace_s=args.grace_seconds,
            stagger_s=args.stagger_seconds,
        )
    )
    print(
        json.dumps(
            {
                "status": state["status"],
                "timeout_triggered": state["timeout_triggered"],
                "cells": {c: {k: v[k] for k in ("exit_code", "stopped_by")} for c, v in state["cells"].items()},
            },
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
